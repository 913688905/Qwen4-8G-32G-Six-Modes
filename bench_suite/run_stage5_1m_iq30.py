#!/usr/bin/env python3
"""Stage 5 Final Step: Authoritative 30-Item Intelligence Benchmark (hard_bench_30.py)
on the #1 1M Champion Config (Strata 0.1.77), saving outputs into 02_Phase2_長上下文128K與512K/raw/."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import psutil
import requests

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NO_PROXY = {"http": None, "https": None}

CTRL_0177 = Path(r"<STRATA_CONTROL_DIR>")
STRATA_PY = CTRL_0177 / "python" / "python.exe"
HARD_BENCH = Path(r"<BENCH_DATA_ROOT>\_bench_suite\hard_bench_30.py")

OUT_DIR = Path(r"<BENCH_DATA_ROOT>\02_Phase2_長上下文128K與512K")
RAW_DIR = OUT_DIR / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)


def kill_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    children = parent.children(recursive=True)
    for c in children:
        try:
            c.terminate()
        except Exception:
            pass
    try:
        parent.terminate()
    except Exception:
        pass
    _, alive = psutil.wait_procs(children + [parent], timeout=6)
    for p in alive:
        try:
            p.kill()
        except Exception:
            pass


def main() -> int:
    if len(sys.argv) < 4:
        print("Usage: python run_stage5_1m_iq30.py <run_id> <cfg_json_path> <label>")
        return 2
    run_id = sys.argv[1]
    cfg_src = Path(sys.argv[2])
    label = sys.argv[3]
    port = 18080

    print(f"\n============================================================", flush=True)
    print(f"STAGE 5 1M CHAMPION 30-ITEM IQ TEST: {run_id} | {label}", flush=True)
    print(f"============================================================", flush=True)

    cfg = json.loads(cfg_src.read_text(encoding="utf-8-sig"))
    srv_log = RAW_DIR / f"{run_id}_server.log"
    eng_log = RAW_DIR / f"{run_id}_engine.log"
    for lp in (srv_log, eng_log):
        if lp.exists():
            lp.unlink()

    cfg["log"] = str(eng_log)
    cfg["port"] = port
    cfg["cwd"] = str(CTRL_0177)
    cfg["lazy_load"] = False
    if isinstance(cfg.get("user_defaults"), dict):
        cfg["user_defaults"]["lazy_load"] = False

    run_cfg = RAW_DIR / f"{run_id}_cfg.json"
    run_cfg.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    env = dict(os.environ)
    for k, v in (cfg.get("env") or {}).items():
        env[str(k)] = str(v)
    env["PYTHONUNBUFFERED"] = "1"

    cmd = [
        str(STRATA_PY), "-m", "serve.server",
        "--engine", "strata",
        "--config", str(run_cfg),
        "--host", "127.0.0.1",
        "--port", str(port),
        "--min-free-vram-mib", "3500",
    ]
    t_load0 = time.perf_counter()
    with open(srv_log, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=str(CTRL_0177), env=env, stdout=lf, stderr=subprocess.STDOUT)

    try:
        loaded = False
        while time.perf_counter() - t_load0 < 180:
            if proc.poll() is not None:
                raise RuntimeError(f"Server exited early rc={proc.returncode}")
            try:
                r = requests.get(f"http://127.0.0.1:{port}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200 and r.json().get("loaded", True):
                    loaded = True
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded:
            raise TimeoutError("Model did not finish loading within 180s")

        load_s = round(time.perf_counter() - t_load0, 2)
        print(f"[IQ30] Loaded {run_id} in {load_s}s! Launching hard_bench_30.py...", flush=True)

        hb_out = RAW_DIR / f"{run_id}_hard30.json"
        hb_cmd = [
            str(STRATA_PY), str(HARD_BENCH),
            "--base-url", f"http://127.0.0.1:{port}",
            "--model", cfg.get("model_name", "qwen4"),
            "--run-id", run_id,
            "--label", label,
            "--out-json", str(hb_out),
            "--max-tokens", "8192",
        ]
        rc = subprocess.run(hb_cmd, check=False).returncode
        print(f"[IQ30] hard_bench_30 exited rc={rc} -> {hb_out}", flush=True)
    finally:
        print(f"[IQ30] Unloading & tearing down {run_id}...", flush=True)
        try:
            requests.post(f"http://127.0.0.1:{port}/unload", json={}, timeout=8, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(2.5)
        out = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used,memory.free,temperature.gpu,power.draw", "--format=csv,noheader"],
            text=True,
        ).strip()
        print(f"[IQ30] Post-teardown GPU: {out}", flush=True)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
