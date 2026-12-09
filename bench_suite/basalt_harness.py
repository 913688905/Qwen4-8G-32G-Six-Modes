#!/usr/bin/env python3
"""Isolated Basalt v0.7.1 server harness: starts `basalt.exe serve` on port 18080,
runs our unified standardized bench_runner.py, and guarantees clean /unload + process tree teardown."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import requests

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NO_PROXY = {"http": None, "https": None}

BASALT_ROOT = Path(r"<BASALT_ROOT>")
BASALT_EXE = BASALT_ROOT / "bin" / "basalt.exe"
STRATA_PY = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\python\python.exe")
CUDA13_DLL_DIR = r"<USER_PROFILE>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.75.1-windows-x86_64-cuda-cuda13"
BENCH_SCRIPT = Path(r"<BENCH_DATA_ROOT>\_bench_suite\bench_runner.py")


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
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True, help="Basalt v2 JSON config path")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--engine-label", default="Basalt 0.7.1")
    ap.add_argument("--quant-label", default="NVFP4 (34.38 GB)")
    ap.add_argument("--draft-label", required=True)
    ap.add_argument("--context-label", required=True)
    ap.add_argument("--kv-label", required=True)
    ap.add_argument("--speed-only", action="store_true")
    ap.add_argument("--skip-pelican", action="store_true")
    ap.add_argument("--extra-env", default="{}", help="JSON dict of extra env vars")
    ap.add_argument("--load-timeout-s", type=int, default=240)
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
    cfg.setdefault("server", {})
    cfg["server"]["host"] = "127.0.0.1"
    cfg["server"]["port"] = args.port
    cfg["server"]["request-lines"] = True

    run_cfg_path = raw_dir / f"{args.run_id}_basalt_config.json"
    run_cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    env = dict(os.environ)
    env["PATH"] = CUDA13_DLL_DIR + os.pathsep + env.get("PATH", "")
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"
    for k, v in json.loads(args.extra_env).items():
        env[str(k)] = str(v)

    srv_log = raw_dir / f"{args.run_id}_engine.log"
    if srv_log.exists():
        srv_log.unlink()

    cmd = [
        str(BASALT_EXE),
        "serve",
        "--config", str(run_cfg_path),
        "--python", str(STRATA_PY),
    ]

    print(f"[BASALT-HARNESS] Starting Basalt on port {args.port} with {run_cfg_path.name}...", flush=True)
    t_start = time.perf_counter()
    with open(srv_log, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=str(BASALT_ROOT), env=env, stdout=lf, stderr=subprocess.STDOUT)

    rc = 1
    model_id = None
    try:
        deadline = t_start + args.load_timeout_s
        loaded_ok = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Basalt server exited early with code {proc.returncode}. Check {srv_log}")
            try:
                r = requests.get(f"http://127.0.0.1:{args.port}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200:
                    h = r.json()
                    if h.get("loaded") is True:
                        model_id = h.get("model")
                        loaded_ok = True
                        break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded_ok:
            raise TimeoutError(f"Basalt model did not finish loading within {args.load_timeout_s}s")

        # Confirm model id via /v1/models
        try:
            mr = requests.get(f"http://127.0.0.1:{args.port}/v1/models", timeout=5, proxies=NO_PROXY)
            if mr.status_code == 200:
                data = mr.json().get("data") or []
                if data:
                    model_id = data[0].get("id") or model_id
        except Exception:
            pass
        if not model_id:
            model_id = "qwen4-35b-a3b-nvfp4"

        cold_load_s = round(time.perf_counter() - t_start, 2)
        print(f"[BASALT-HARNESS] Server loaded & ready in {cold_load_s}s (model={model_id})! Running benchmark...", flush=True)

        bcmd = [
            str(STRATA_PY),
            str(BENCH_SCRIPT),
            "--base-url", f"http://127.0.0.1:{args.port}",
            "--model", model_id,
            "--engine-log", str(srv_log),
            "--config-snapshot", str(run_cfg_path),
            "--out-dir", str(out_dir),
            "--run-id", args.run_id,
            "--title", args.title,
            "--engine-label", args.engine_label,
            "--quant-label", args.quant_label,
            "--draft-label", args.draft_label,
            "--context-label", args.context_label,
            "--kv-label", args.kv_label,
            "--cold-load-s", str(cold_load_s),
        ]
        if args.speed_only:
            bcmd.append("--speed-only")
        if args.skip_pelican:
            bcmd.append("--skip-pelican")

        br = subprocess.run(bcmd, check=False)
        rc = br.returncode
    finally:
        print("[BASALT-HARNESS] Unloading model and terminating Basalt test server...", flush=True)
        try:
            requests.post(f"http://127.0.0.1:{args.port}/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(1.5)
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader"],
                text=True, timeout=5
            ).strip()
            print(f"[BASALT-HARNESS] Post-teardown GPU: {out}", flush=True)
        except Exception:
            pass

    return rc


if __name__ == "__main__":
    raise SystemExit(main())
