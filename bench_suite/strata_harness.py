#!/usr/bin/env python3
"""Isolated Strata server harness: starts a dedicated serve.server on port 18080,
runs bench_runner.py, and guarantees clean /unload + process tree teardown."""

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
BENCH_SCRIPT = Path(r"<BENCH_DATA_ROOT>\_bench_suite\bench_runner.py")


def wait_health(port: int, timeout_s: int = 180) -> dict:
    t0 = time.perf_counter()
    url = f"http://127.0.0.1:{port}/health"
    while time.perf_counter() - t0 < timeout_s:
        try:
            r = requests.get(url, timeout=3, proxies=NO_PROXY)
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        time.sleep(1.0)
    raise TimeoutError(f"Strata server on port {port} did not become healthy in {timeout_s}s")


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
    ap.add_argument("--strata-root", default=r"<USER_PROFILE>\AppData\Local\Strata\terminal\current")
    ap.add_argument("--config", required=True)
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--engine-label", required=True)
    ap.add_argument("--quant-label", required=True)
    ap.add_argument("--draft-label", required=True)
    ap.add_argument("--context-label", required=True)
    ap.add_argument("--kv-label", required=True)
    ap.add_argument("--speed-only", action="store_true")
    ap.add_argument("--skip-pelican", action="store_true")
    ap.add_argument("--min-free-vram-mib", type=int, default=4500)
    args = ap.parse_args()

    strata_root = Path(args.strata_root)
    strata_py = strata_root / "python" / "python.exe"
    out_dir = Path(args.out_dir)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    # Create a per-run copy of config with dedicated engine log and port (never mutates original!)
    cfg = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
    eng_log = raw_dir / f"{args.run_id}_engine.log"
    if eng_log.exists():
        eng_log.unlink()
    cfg["log"] = str(eng_log)
    cfg["port"] = args.port
    cfg["cwd"] = str(strata_root)
    cfg["lazy_load"] = False  # Measure exact cold load cleanly during startup!
    if "user_defaults" in cfg and isinstance(cfg["user_defaults"], dict):
        cfg["user_defaults"]["lazy_load"] = False

    run_cfg_path = raw_dir / f"{args.run_id}_launch_config.json"
    run_cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    env = dict(os.environ)
    for k, v in (cfg.get("env") or {}).items():
        env[str(k)] = str(v)
    env["PYTHONUNBUFFERED"] = "1"

    srv_log = raw_dir / f"{args.run_id}_server.log"
    cmd = [
        str(strata_py),
        "-m", "serve.server",
        "--engine", "strata",
        "--config", str(run_cfg_path),
        "--host", "127.0.0.1",
        "--port", str(args.port),
        "--min-free-vram-mib", str(args.min_free_vram_mib),
    ]

    print(f"[HARNESS] Starting Strata on port {args.port} with {run_cfg_path.name}...", flush=True)
    t_start = time.perf_counter()
    with open(srv_log, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=str(strata_root), env=env, stdout=lf, stderr=subprocess.STDOUT)

    rc = 1
    try:
        # Wait until /health returns loaded=True (or status ok)
        deadline = t_start + 240
        loaded_ok = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Strata server exited early with code {proc.returncode}. Check {srv_log}")
            try:
                r = requests.get(f"http://127.0.0.1:{args.port}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200:
                    h = r.json()
                    if h.get("loaded", True):
                        loaded_ok = True
                        break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded_ok:
            raise TimeoutError("Model did not finish loading within 240s")

        cold_load_s = round(time.perf_counter() - t_start, 2)
        print(f"[HARNESS] Server loaded & ready in {cold_load_s}s! Running benchmark...", flush=True)

        bcmd = [
            str(strata_py),
            str(BENCH_SCRIPT),
            "--base-url", f"http://127.0.0.1:{args.port}",
            "--model", cfg.get("model_name", "qwen4"),
            "--engine-log", str(eng_log),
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
        print("[HARNESS] Unloading model and terminating test server...", flush=True)
        try:
            requests.post(f"http://127.0.0.1:{args.port}/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(1.5)
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu", "--format=csv,noheader"],
                text=True, timeout=5
            ).strip()
            print(f"[HARNESS] Post-teardown GPU: {out}", flush=True)
        except Exception:
            pass

    return rc


if __name__ == "__main__":
    raise SystemExit(main())
