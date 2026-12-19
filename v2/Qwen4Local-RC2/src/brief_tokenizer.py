"""Bounded reuse of the shipped tokenizer for short manual mode-six follow-ups."""
import json
from pathlib import Path
import subprocess
import threading
import time

import psutil

from contract import ObservationCount, count_text
from owned_engine import Job
from paths import GIB, SP, STRATA, remaining
from policy import commit_free
from portable_limits import TOKENIZER_COMMIT_GIB, TOKENIZER_RAM_GIB
from resources import Busy


def exchange(proc, packet, reply, done):
    # Both directions may block on a full Windows pipe. Never do I/O on the
    # thread that enforces cancellation and the deadline.
    try:
        proc.stdin.write(packet)
        proc.stdin.flush()
        reply.append(proc.stdout.readline(128))
    except (OSError, ValueError):
        pass
    finally:
        done.set()


def parse_reply(raw, serial):
    if not raw.endswith(b"\n") or len(raw) >= 128:
        raise ValueError("tokenizer framing")
    row = json.loads(raw)
    if (type(row) is not list or len(row) != 2 or not all(type(v) is int for v in row)
            or row[0] != serial or not 1 <= row[1] <= 262144):
        raise ValueError("tokenizer response")
    return row[1]


class BriefTokenizer:
    TTL = 20
    TIMEOUT = 8

    def __init__(self, stop, *, bounded=False):
        self.stop = stop
        self.bounded = bounded
        self.lock = threading.Lock()
        self.job = self.version = self.io = None
        self.last = self.serial = 0
        self.failed = False

    def _release(self):
        job, self.job = self.job, None
        self.version = None
        if job:
            try:
                job.close()  # close kill-on-close Job first to break either pipe
            finally:
                if self.io:
                    self.io.join(1)
                self.io = None
                if job.proc:
                    for pipe in (job.proc.stdin, job.proc.stdout):
                        if pipe is not None:
                            try:
                                pipe.close()
                            except OSError:
                                pass

    def close(self):
        with self.lock:
            self._release()

    def expire(self):
        if self.job is not None and self.lock.acquire(False):
            try:
                if self.job and (self.stop.is_set() or time.monotonic()-self.last >= self.TTL):
                    self._release()
            finally:
                self.lock.release()

    def _check_start(self):
        if self.stop.is_set():
            raise Busy("session stopped")

    def _fallback(self,plain,base):
        self._release()
        if self.bounded:
            raise Busy("private tokenizer unavailable")
        return count_text([plain],base=base)[0]

    def length(self, plain, base, *, warm, one_shot=False):
        with self.lock:
            if self.stop.is_set():
                raise Busy("session stopped")
            self.serial += 1
            packet = json.dumps([self.serial, plain], ensure_ascii=False).encode("utf8")+b"\n"
            allowed = {"messages", "max_tokens", "reasoning_effort"}
            if one_shot:
                # A private pet API request can carry a leading persona and sampling
                # options. The entire request goes to the same local template counter.
                allowed.update(("temperature", "top_p", "seed", "stop"))
            if (self.failed or len(packet)>65536 or base!="1_std_strata"
                    or set(plain)-allowed
                    or any((m["role"] not in ("user","assistant") and
                            not (one_shot and i == 0 and m["role"] == "system"))
                           or not _is_plain(m["content"],one_shot)
                           for i,m in enumerate(plain["messages"]))):
                return self._fallback(plain,base)
            try:
                version = ObservationCount.version(base)
                if self.job and (version != self.version or time.monotonic()-self.last >= self.TTL):
                    self._release()
                if (psutil.virtual_memory().available/GIB < (4 if warm else TOKENIZER_RAM_GIB)
                        or commit_free() < (3 if warm else TOKENIZER_COMMIT_GIB)):
                    return self._fallback(plain,base)
                end = time.monotonic()+min(remaining(),self.TIMEOUT)
                if not self.job:
                    self.job = Job(single=True, background=True, memory_mib=384)
                    self.job.launch([str(SP), "-I", "-B", str(Path(__file__).with_name("token_count.py")),
                                     str(STRATA), str(version[0]), "--pipe"],
                                    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, cwd=STRATA, before_resume=self._check_start)
                    self.version = version
                done, reply = threading.Event(), []
                self.io = threading.Thread(target=exchange, args=(self.job.proc, packet, reply, done),
                                           name="xiaoqian-count", daemon=True)
                self.io.start()
                while not done.wait(.05):
                    if self.stop.is_set() or time.monotonic() >= end:
                        raise TimeoutError()
                self.io.join()
                self.io = None
                if (not reply or self.stop.is_set() or time.monotonic() >= end
                        or ObservationCount.version(base) != version):
                    raise ValueError("tokenizer interrupted")
                n = parse_reply(reply[0], self.serial)
                self.last = time.monotonic()
                return n
            except Exception:
                self.failed = True
                self._release()
                raise Busy("brief tokenizer unavailable") from None


def _is_plain(content,blocks):
    if isinstance(content,str):
        return True
    return (blocks and isinstance(content,list) and bool(content) and
            all(isinstance(t,dict) and set(t)=={"type","text"} and t["type"]=="text"
                and isinstance(t["text"],str) for t in content))


def once(plain,base,warm,stop):
    """Use the same kill-on-close worker for one count. Never retain the process."""
    worker=BriefTokenizer(stop,bounded=True)
    try:
        return worker.length(plain,base,warm=warm,one_shot=True)
    finally:
        worker.close()
