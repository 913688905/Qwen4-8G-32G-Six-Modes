"""Opt-in text handoff to a user-configured HTTPS Chat Completions endpoint."""
import hashlib
import hmac
import http.client
import json
import os
from pathlib import Path
import re
import socket
import tempfile
from threading import Event, Lock, Thread
from time import monotonic
from urllib.parse import urlsplit

import win32crypt

from access import secret
from xiaoqian_cloud import CloudHandoff, Reply

EXAMPLE = Path(__file__).resolve().parents[1] / "config" / "xiaoqian-cloud.example.json"
MAX_RESPONSE = 512 * 1024


def init_cloud(runtime):
    path = runtime / "xiaoqian-cloud.json"
    if not path.exists():
        with path.open("x", encoding="utf-8") as out:
            out.write(EXAMPLE.read_text(encoding="utf-8-sig"))


def endpoint(value):
    if not isinstance(value, str) or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::\d+)?/[A-Za-z0-9_./~-]+", value):
        raise ValueError("expected HTTPS endpoint")
    url = urlsplit(value)
    path = url.path.rstrip("/")
    if (not url.hostname or not path.endswith("/chat/completions") or url.port == 0 or
            len(value) > 512 or ".." in path.split("/")):
        raise ValueError("expected complete chat URL")
    port = "" if url.port in (None, 443) else f":{url.port}"
    return f"https://{url.hostname}{port}{path}"


def read_cloud(runtime, *, configuring=False):
    path = runtime / "xiaoqian-cloud.json"
    if not path.exists() and not configuring:
        return None
    def unique(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("duplicate field")
        return dict(pairs)
    cfg = json.loads(path.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(cfg, dict) or set(cfg) != {"enabled","provider","model","endpoint","keywords"}:
        raise ValueError("invalid fields")
    if type(cfg["enabled"]) is not bool:
        raise ValueError("invalid enabled")
    if not cfg["enabled"] and not configuring:
        return None
    cfg["endpoint"] = endpoint(cfg["endpoint"])
    if not isinstance(cfg["keywords"], list) or len(cfg["keywords"]) > 64 or not all(
            type(term) is str and 1 <= len(term.strip()) <= 64 for term in cfg["keywords"]):
        raise ValueError("invalid keywords")
    # Validate display names with the same limits as the preview.
    CloudHandoff(lambda: None, provider=cfg["provider"], model=cfg["model"])
    return cfg


def entropy(cfg):
    return hashlib.sha256(json.dumps([cfg[k] for k in ("endpoint", "model", "provider")]).encode()).digest()


def save_provider_key(runtime, cfg, key):
    if not re.fullmatch(r"[!-~]{1,4096}", key):
        raise ValueError("invalid provider key")
    blob = win32crypt.CryptProtectData(key.encode("ascii"), "Xiaoqian provider", entropy(cfg), None, None, 1)
    with tempfile.NamedTemporaryFile(dir=runtime, delete=False) as tmp:
        tmp.write(blob)
    os.replace(tmp.name, runtime / "xiaoqian-provider.dpapi")
    grant(runtime, create=True)


def grant(runtime, *, create=False):
    value = secret(runtime / "xiaoqian-cloud.dpapi", create=create)
    if not re.fullmatch("[0-9a-f]{64}", value):
        raise ValueError("invalid grant")
    return value


class Transport:
    def __init__(self, cfg, key):
        self.url = urlsplit(cfg["endpoint"])
        self._key = key
        self._flight = Lock()

    def __call__(self, preview, *, deadline, cancel):
        # A stalled DNS lookup may outlive the deadline. Keep the single-flight
        # lock until its worker exits, and never write a request after that wait.
        if cancel.is_set() or monotonic() >= deadline:
            raise TimeoutError
        content = preview.question
        if preview.summary:
            content += "\n\n使用者確認的補充背景\n" + preview.summary
        body = json.dumps(dict(model=preview.model, messages=[dict(role="user", content=content)],
                               stream=False, max_tokens=preview.max_output_tokens), ensure_ascii=False).encode()
        client = http.client.HTTPSConnection(self.url.hostname, self.url.port, timeout=10)
        client.auto_open = False
        done, result = Event(), []
        sockets = []
        def remaining():
            seconds = deadline - monotonic()
            if seconds <= 0 or cancel.is_set():
                raise TimeoutError
            return seconds

        def work():
            try:
                remaining()
                client.connect()
                # HTTPConnection can clear .sock after receiving Connection: close
                # while the response body is still blocking on that same socket.
                sockets.append(client.sock)
                client.sock.settimeout(remaining())
                remaining()
                client.request("POST", self.url.path, body, {"Content-Type":"application/json",
                               "Authorization":"Bearer " + self._key})
                client.sock.settimeout(remaining())
                with client.getresponse() as response:
                    if response.status != 200:
                        raise ValueError
                    raw = response.read(MAX_RESPONSE + 1)
                    if len(raw) > MAX_RESPONSE:
                        raise ValueError
                data = json.loads(raw.decode("utf-8"))
                choice = data["choices"][0]
                msg = choice["message"]
                if (choice.get("finish_reason") != "stop" or msg.get("tool_calls") or msg.get("function_call")
                        or msg.get("role") != "assistant" or "error" in data):
                    raise ValueError
                result.append(Reply(msg["content"].replace("\r\n", "\n"),
                                    total_tokens=(data.get("usage") or {}).get("total_tokens")))
            except TimeoutError:
                result.append("timeout")
            except Exception:
                result.append("unavailable")
            finally:
                try:
                    client.close()
                finally:
                    self._flight.release()
                    done.set()

        if not self._flight.acquire(False):
            raise RuntimeError("previous request ending")
        try:
            Thread(target=work, name="xiaoqian-cloud", daemon=True).start()
        except BaseException:
            self._flight.release()
            raise
        try:
            while not done.wait(min(.05, remaining())):
                pass
            remaining()
        except TimeoutError:
            sock = sockets[0] if sockets else client.sock
            if sock is not None:
                try:
                    sock.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
            raise
        if result[0] == "timeout":
            raise TimeoutError
        if not isinstance(result[0], Reply):
            raise RuntimeError("cloud unavailable")
        return result[0]


class CloudAPI:
    def __init__(self, cfg, token, adapter):
        self._token = token
        self.cfg = cfg
        self.handoff = CloudHandoff(adapter, provider=cfg["provider"], model=cfg["model"])

    def authorized(self, headers):
        given = headers.get_all("X-Xiaoqian-Cloud") or []
        return len(given) == 1 and hmac.compare_digest(given[0].encode("latin1"), self._token.encode("ascii"))

    def request(self, action, req):
        if action == "prepare":
            if set(req) - {"question","summary"}:
                raise ValueError
            preview = self.handoff.prepare(req["question"], summary=req.get("summary", ""))
            if not preview:
                return {"status":"busy"}
            return dict(status="needs_confirmation", endpoint=self.cfg["endpoint"], expires_in_s=60,
                        **preview._asdict())
        rid = req["request_id"]
        if type(rid) is not str or not re.fullmatch("[0-9a-f]{32}", rid):
            raise ValueError
        if action == "cancel" and set(req) == {"request_id"}:
            return {"status":"cancelled" if self.handoff.cancel_by_id(rid) else "stale"}
        if action != "send" or set(req) != {"request_id","confirmed"} or type(req["confirmed"]) is not bool:
            raise ValueError
        result = self.handoff.send_by_id(rid, confirmed=req["confirmed"])
        if result.status != "ok":
            return {"status":result.status}
        return dict(status="ok", origin="cloud", provider=self.cfg["provider"], model=self.cfg["model"],
                    reply=result.reply.text, total_tokens=result.reply.total_tokens)


def load_cloud(runtime):
    cfg = read_cloud(runtime)
    if not cfg:
        return None
    blob = (runtime / "xiaoqian-provider.dpapi").read_bytes()
    key = win32crypt.CryptUnprotectData(blob, entropy(cfg), None, None, 1)[1].decode("ascii")
    if not re.fullmatch(r"[!-~]{1,4096}", key):
        raise ValueError("invalid key")
    return CloudAPI(cfg, grant(runtime), Transport(cfg, key))
