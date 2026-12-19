"""Read only the local inbox. Export to a fresh outbox name without overwriting."""
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from owned_engine import Job
from paths import MIB, ROOT


def resolve_name(directory, name):
    if not isinstance(name,str) or not re.fullmatch(r"[\w][\w .()\-]{0,134}\.[a-zA-Z0-9]{1,5}",name):
        raise ValueError("simple document name required")
    if Path(name).is_reserved():
        raise ValueError("reserved filename")
    if directory.is_symlink() or directory.resolve() != directory.absolute():
        raise ValueError("linked directory not allowed")
    target = directory/name
    if target.is_symlink() or target.resolve().parent != directory.resolve():
        raise ValueError("link outside document directory")
    return target


def convert(action, suffix, payload):
    worker = Path(__file__).with_name("office_worker.py")
    job = Job(memory_mib=640)
    try:
        proc = job.launch([sys.executable,"-I","-B",str(worker),action,suffix], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE,stderr=subprocess.PIPE, cwd=worker.parent,
                          env={**{k:os.environ[k] for k in ("SystemRoot","TEMP","TMP") if k in os.environ},
                               "OPENPYXL_NUMPY":"False", "OPENBLAS_NUM_THREADS":"1", "OMP_NUM_THREADS":"1"})
        result, err = proc.communicate(payload,timeout=35)
        if proc.returncode:
            raise ValueError("document conversion failed: "+err.decode("utf-8","replace")[-190:])
        return result
    finally:
        job.close()


class Office:
    def __init__(self, *, enabled=False, directory=ROOT/"office"):
        self.enabled = enabled
        self.root = Path(directory).absolute()
        self.inbox = self.root/"inbox"
        self.outbox = self.root/"outbox"
        if enabled:
            if self.root.resolve()!=self.root:
                raise ValueError("linked office root")
            for d in (self.inbox,self.outbox):
                d.mkdir(exist_ok=True, parents=True)

    def read(self, name):
        if not self.enabled:
            raise PermissionError("office access disabled")
        path = resolve_name(self.inbox,name)
        with path.open("rb") as f:
            payload = f.read(24*MIB+1)
        if len(payload)>24*MIB:
            raise ValueError("document too large")
        return convert("read",path.suffix.lower(),payload).decode("utf-8")

    def export(self, name, data):
        if not self.enabled:
            raise PermissionError("office access disabled")
        dest = resolve_name(self.outbox,name)
        raw = convert("write",dest.suffix.lower(),json.dumps(data,ensure_ascii=False,allow_nan=False).encode())
        with dest.open("xb") as f:
            f.write(raw)
        return {"name":dest.name, "bytes":len(raw)}
