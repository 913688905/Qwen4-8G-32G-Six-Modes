"""Machine-specific inputs. Never write to the installed switcher, toolkit or archives."""
import hashlib
import importlib.util
import json
import os
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASE = Path(os.environ.get("QW4_BASE") or ROOT/"runtime/bundle")
V2 = ROOT/"reference"
BENCH = ROOT/"bench_suite"
LEGACY = ROOT/"legacy"
ART = ROOT / "artifacts"
RUNTIME = ROOT / "runtime"
PORT = 18080
MIB = 1 << 20
GIB = 1 << 30


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, data):
    path = Path(path)
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2, default=str, allow_nan=False) + "\n",
                   encoding="utf-8")
    # A Windows reader without FILE_SHARE_DELETE can briefly prevent an atomic rename.
    # Retain the old complete checkpoint while waiting. Never truncate the visible file.
    for delay in (.01, .02, .04, .08, .16, .32, .64, None):
        try:
            tmp.replace(path)
            return
        except PermissionError:
            if delay is None:
                raise
            time.sleep(delay)


def stamp():
    return datetime.now().astimezone().isoformat(timespec="milliseconds")


def remaining():
    end = os.environ.get("QW4_STOP_AT")
    if not end:
        return float("inf")
    dt = datetime.fromisoformat(end)
    if not dt.tzinfo:
        raise ValueError("Specify QW4_STOP_AT with a timezone")
    return dt.timestamp() - time.time()


def load_module(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    obj = importlib.util.module_from_spec(spec)
    sys.modules[name] = obj
    spec.loader.exec_module(obj)
    return obj


def verified_switcher_path():
    source = BASE / "qwen4_mode_switcher.py"
    # An unreviewed upstream change might bypass the isolated hooks.
    if hashlib.sha256(source.read_bytes()).hexdigest() != "62aee6ede3e9c4dd4e479eca734e32f05656e2219c2267c07e1a774add428751":
        raise RuntimeError("Upstream switcher changed. Review integration before launching.")
    return source


def switcher():
    return load_module(verified_switcher_path(), "_isolated_switcher")


REG = read(BASE / "modes_registry.json")
STRATA = Path(REG["strata_terminal_root"])
SP = STRATA / "python/python.exe"


def profile(name):
    return read(BASE / REG["modes"][name]["profile"])


def set_arg(cfg, key, new):
    args = cfg["args"]
    if key in args:
        i = args.index(key)
        if new is None:
            del args[i:i+2]
        else:
            args[i+1] = str(new)
    elif new is not None:
        args.extend([key, str(new)])


def arg(cfg, key):
    args = cfg["args"]
    return args[args.index(key)+1] if key in args else None
