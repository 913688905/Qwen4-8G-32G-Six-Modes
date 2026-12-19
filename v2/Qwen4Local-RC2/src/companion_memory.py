"""Host-selected local notes. No automatic prompt, screen, history or tool lookup."""
import json
import msvcrt
import os
from pathlib import Path
import tempfile
import unicodedata

import win32crypt

from live_memory import attach

ROOT = Path(__file__).resolve().parents[1] / "runtime" / "notes"
SCOPES = ("xiaoqian", "shared")
LIMIT = 512


def label(value):
    if not isinstance(value, str) or len(value)>128:
        raise ValueError("請使用文字標題。")
    text = unicodedata.normalize("NFKC", value).casefold().strip()
    if not 2 <= len(text) <= 40 or not any(c.isalnum() for c in text) or not all(c.isalnum() or c in " ._-" for c in text):
        raise ValueError("標題或別名限 2 到 40 字，可用文字、數字、空格、點、底線和連字號。")
    return text


def safe(path):
    if path.resolve() != path or (path.exists() and
                                   (not path.is_file() or path.stat().st_nlink != 1)):
        raise ValueError("筆記路徑無效。")
    return path


class Notes:
    """Each scope is separate. A missing private key never falls back to shared."""
    def __init__(self, scope, directory=None):
        if scope not in SCOPES:
            raise ValueError("請指定小千私用或跨模式共用。")
        self.path = safe(Path(directory or ROOT)/(scope+".dpapi"))
        self.entropy = ("Qwen4Local/notes/v1/"+scope).encode("ascii")

    def _read(self):
        if not safe(self.path).exists():
            return {}
        try:
            if self.path.stat().st_size > 2*1024*1024:
                raise ValueError()
            _, plain = win32crypt.CryptUnprotectData(self.path.read_bytes(), self.entropy, None, None, 1)
            items = json.loads(plain)
            if not isinstance(items, dict) or len(items) > LIMIT:
                raise ValueError()
            return items
        except Exception:
            raise ValueError("無法解密本機筆記，已停止讀寫。") from None

    def entries(self):
        return [item for item in self._read().values() if item["value"] is not None]

    def revision(self, title):
        return self._read().get(label(title), {}).get("rev", 0)

    def lookup(self, subject):
        name = label(subject)
        hits = [f for f in self.entries() if name in {label(v) for v in [f["title"], *f["aliases"]]}]
        return hits[0] if len(hits) == 1 else None

    def edit(self, title, value, *, aliases=(), confirmed=False, revision=None):
        if confirmed is not True:
            raise PermissionError("修改前請明確確認。")
        key = label(title)
        if value is not None and (not isinstance(value, str) or not 1 <= len(value) <= 120
                or not value.strip() or not value.replace("\u3000"," ").isprintable() or "<|" in value or "|>" in value):
            raise ValueError("請填寫 1 到 120 字的單行純文字。")
        if not isinstance(aliases, (list, tuple)) or len(aliases) > 7:
            raise ValueError("別名上限 7 個。")
        names = [label(alias) for alias in aliases]
        if len(set([key, *names])) != 1 + len(names):
            raise ValueError("標題或別名重複。")
        safe(self.path).parent.mkdir(parents=True, exist_ok=True)
        with safe(self.path.with_suffix(".lock")).open("a+b") as lock:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError:
                raise ValueError("另一個視窗正在更新筆記。") from None
            try:
                items = self._read()
                old = items.get(key)
                rev = old["rev"] if old else 0
                if revision is not None and (type(revision) is not int or revision != rev):
                    raise ValueError("筆記已變更，請重新讀取。")
                if value is None and (not old or old["value"] is None):
                    raise ValueError("請使用要刪除的完整標題。")
                if not old and len(items) >= LIMIT:
                    raise ValueError("本區筆記已滿。")
                # Shared aliases can be ambiguous and then fail closed. A title
                # must always remain addressable to edit or revoke its aliases.
                if value is not None and any(other != key and item["value"] is not None and
                        (other in names or key in {label(a) for a in item["aliases"]})
                        for other,item in items.items()):
                    raise ValueError("別名與另一筆標題衝突。")
                items[key] = dict(title=title.strip(), aliases=[a.strip() for a in aliases] if value else [],
                                  value=value, rev=rev+1)
                raw = json.dumps(items, ensure_ascii=False).encode("utf8")
                data = win32crypt.CryptProtectData(raw, "Qwen4Local", self.entropy, None, None, 1)
                if len(data)>2*1024*1024:
                    raise ValueError("本區筆記已滿。")
                tmp = None
                try:
                    with tempfile.NamedTemporaryFile(dir=self.path.parent, delete=False) as fh:
                        tmp = Path(fh.name)
                        fh.write(data)
                        fh.flush()
                        os.fsync(fh.fileno())
                    tmp.replace(safe(self.path))
                finally:
                    if tmp is not None:
                        tmp.unlink(missing_ok=True)
                return rev+1
            finally:
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def selected_current(note):
    if note is None:
        return True
    try:
        scope, name, revision = note
        item = Notes(scope)._read().get(label(name))
        return bool(item and item["value"] is not None and
                    type(revision) is int and revision == item["rev"])
    except (OSError, ValueError, TypeError, KeyError):
        return False


def reference(data, scope, name, revision=None):
    """Explicit one-turn use on the host before routing and counting. No history."""
    messages = data.get("messages")
    if (set(data) - {"messages", "reasoning_effort", "max_tokens", "mode", "context_window"}
            or not isinstance(messages, list) or len(messages) != 1 or not isinstance(messages[0],dict)
            or set(messages[0]) != {"role","content"} or messages[0]["role"] != "user"
            or not isinstance(messages[0]["content"], str) or not messages[0]["content"].strip()):
        raise ValueError("引用筆記僅支援單次純文字提問。")
    store = Notes(scope)
    # The panel carries a title and its revision from selection time. An alias
    # newly given to another item after deletion cannot redirect this selection.
    item = store.lookup(name) if revision is None else store._read().get(label(name))
    if (not item or item["value"] is None or
            (revision is not None and (type(revision) is not int or revision != item["rev"]))):
        raise ValueError("筆記已變更、不存在或別名不唯一。")
    return attach(data, [(name, item["value"])])
