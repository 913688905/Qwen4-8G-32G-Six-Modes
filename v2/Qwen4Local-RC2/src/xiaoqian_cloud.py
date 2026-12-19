"""Optional, text-only escalation for a trusted local UI. No transport or auto-routing."""
from threading import Event, Lock
from time import monotonic
from typing import NamedTuple, Protocol
from unicodedata import category
from uuid import uuid4


class Preview(NamedTuple):
    request_id: str
    provider: str
    model: str
    question: str
    summary: str
    max_output_tokens: int = 1024

    def __repr__(self):
        return f"Preview({self.request_id})"


class Reply(NamedTuple):
    text: str
    sources: tuple[str, ...] = ()
    total_tokens: int | None = None

    def __repr__(self):
        return "Reply(<private>)"


class Result(NamedTuple):
    status: str
    reply: Reply | None = None


class Adapter(Protocol):
    """Honor the deadline and cancellation, cap output, never retry or invoke tools."""

    def __call__(self, request: Preview, *, deadline: float, cancel: Event) -> Reply: ...


def _text(value, limit, *, multiline=False):
    if type(value) is not str or len(value) > limit or not value.strip():
        return False
    return all((multiline and ch == "\n") or category(ch) not in
               {"Cc", "Cf", "Cs", "Zl", "Zp"} for ch in value)


def _valid(reply):
    return (type(reply) is Reply and _text(reply.text, 16384, multiline=True)
            and type(reply.sources) is tuple and len(reply.sources) <= 8
            and all(_text(item, 512) for item in reply.sources)
            and (reply.total_tokens is None or
                 (type(reply.total_tokens) is int and 0 <= reply.total_tokens <= 10_000_000)))


class CloudHandoff:
    """One destination per instance. Only explicit UI confirmation may call send()."""

    def __init__(self, adapter: Adapter | None = None, *, provider="", model=""):
        if adapter is not None and not (callable(adapter) and _text(provider, 80) and _text(model, 120)):
            raise ValueError("invalid cloud destination")
        self._adapter = adapter
        self._provider, self._model = provider, model
        self._lock = Lock()
        self._pending = self._active = None
        self._expires = 0.0
        self._cancel = Event()

    def prepare(self, question: str, *, summary: str = "") -> Preview | None:
        """Replace any previous preview. None means no adapter or another call in progress."""
        with self._lock:
            self._pending = None
            if self._adapter is None or self._active is not None:
                return None
            if not _text(question, 4096, multiline=True) or not (
                    type(summary) is str and (not summary or _text(summary, 2048, multiline=True))):
                raise ValueError("invalid transfer text")
            self._pending = Preview(uuid4().hex, self._provider, self._model, question, summary)
            self._expires = monotonic() + 60
            return self._pending

    def cancel(self, preview: Preview) -> bool:
        """Discard this preview or signal its active adapter. Does not retract sent data."""
        with self._lock:
            if preview is None:
                return False
            if preview is self._pending:
                self._pending = None
                return True
            if preview is self._active:
                self._cancel.set()
                return True
            return False

    def _resolve(self, request_id, *, active=False):
        # send/cancel still recheck object identity under the lock. A superseded
        # ID can never confirm or cancel another request.
        with self._lock:
            item = self._active if active and self._active is not None else self._pending
            return item if item is not None and item.request_id == request_id else None

    def send_by_id(self, request_id, *, confirmed=False):
        return self.send(self._resolve(request_id), confirmed=confirmed)

    def cancel_by_id(self, request_id):
        return self.cancel(self._resolve(request_id, active=True))

    def stop(self):
        with self._lock:
            self._pending = None
            self._cancel.set()
            self._adapter = None

    def send(self, preview: Preview, *, confirmed: bool = False) -> Result:
        """Blocking. Call on a worker. Late replies are discarded even for a slow adapter."""
        with self._lock:
            if self._adapter is None:
                return Result("disabled")
            if self._active is not None:
                return Result("busy")
            if preview is None or preview is not self._pending:
                return Result("stale")
            self._pending = None
            if confirmed is not True:
                return Result("declined")
            now = monotonic()
            if now >= self._expires:
                return Result("expired")
            deadline = now + 30
            self._cancel = Event()
            self._active = preview
            adapter = self._adapter
        try:
            reply = adapter(preview, deadline=deadline, cancel=self._cancel)
            result = Result("ok", reply) if _valid(reply) else Result("invalid_reply")
        except TimeoutError:
            result = Result("timeout")
        except Exception:
            result = Result("unavailable")
        finally:
            with self._lock:
                self._active = None
                cancelled = self._cancel.is_set()
                late = monotonic() >= deadline
        if cancelled:
            return Result("cancelled")
        if late:
            return Result("timeout")
        return result
