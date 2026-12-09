#!/usr/bin/env python3
"""Stage 4e Step 2: 30-Item Authoritative Hard Stress Tests on Strata 0.1.77 (0.2.29).

Runs exact same hard_bench_30.py (greedy temp=0.0, effort=low, max_tokens=8192) on the top
Strata 0.1.77 candidates discovered in run_strata_0177_4e.py, using isolated control-0.1.77
and engine 0.1.77 side-by-side without touching port 8080 or production installs.

Usage:
  python run_strata_0177_4e_stress.py <run_id> <base_cfg_path> <label> [<run_id2> <base_cfg_path2> <label2> ...]
"""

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

OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ")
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


def inspect_engine_log(log_path: Path) -> dict:
    if not log_path.exists():
        return {}
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    blobs = [int(x) for x in re.findall(r"(\d+) blob reads from the file", txt)]
    vram_free = re.findall(r"(\d+) MiB of VRAM free with everything loaded", txt, re.I)
    slots = re.findall(r"expert cache (\d+) slots,\s*([\d.]+)\s*GiB", txt, re.I)
    return {
        "verify_timeouts": len(re.findall(r"timed out|timeout", txt, re.I)),
        "total_file_blobs": sum(blobs),
        "vram_free_loaded": vram_free[-1] if vram_free else None,
        "gpu_slots": str(slots[-1]) if slots else None,
    }


def run_one(run_id: str, cfg_src: Path, label: str, port: int = 18080) -> dict:
    print(f"\n============================================================", flush=True)
    print(f"STRESS 30-ITEM: {run_id} | {label}", flush=True)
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
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"
    for k, v in (cfg.get("env") or {}).items():
        env[str(k)] = str(v)

    cmd = [
        str(STRATA_PY), "-m", "serve.server",
        "--engine", "strata",
        "--config", str(run_cfg),
        "--host", "127.0.0.1",
        "--port", str(port),
        "--min-free-vram-mib", "4500",
    ]
    t0 = time.perf_counter()
    with open(srv_log, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=str(CTRL_0177), env=env, stdout=lf, stderr=subprocess.STDOUT)

    out_json = RAW_DIR / f"{run_id}_hard30.json"
    summary = {"run_id": run_id, "label": label, "cfg_src": str(cfg_src), "rc": 1}

    try:
        deadline = t0 + 240
        loaded = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"{run_id} exited early rc={proc.returncode}")
            try:
                r = requests.get(f"http://127.0.0.1:{port}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200 and r.json().get("loaded", True) is True:
                    loaded = True
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded:
            raise TimeoutError(f"{run_id} did not load within 240s")

        model_id = cfg.get("model_name", "qwen4")
        try:
            mr = requests.get(f"http://127.0.0.1:{port}/v1/models", timeout=5, proxies=NO_PROXY)
            if mr.status_code == 200 and (mr.json().get("data") or []):
                model_id = mr.json()["data"][0].get("id") or model_id
        except Exception:
            pass

        cold_s = round(time.perf_counter() - t0, 2)
        print(f"[{run_id}] Loaded in {cold_s}s (model={model_id}). Running 30 hard items...", flush=True)

        bcmd = [
            str(STRATA_PY), str(HARD_BENCH),
            "--base-url", f"http://127.0.0.1:{port}",
            "--model", model_id,
            "--run-id", run_id,
            "--label", label,
            "--out-json", str(out_json),
        ]
        rc = subprocess.run(bcmd, check=False).returncode
        summary["rc"] = rc
        summary["cold_load_s"] = cold_s
        if out_json.exists():
            data = json.loads(out_json.read_text(encoding="utf-8"))
            items = data.get("items") or []
            ok_tps = [it["wall_tps"] for it in items if not it.get("error") and it.get("wall_tps", 0) > 0]
            summary.update({
                "total_pass": data["total_pass"],
                "total_items": data["total_items"],
                "accuracy_pct": data["accuracy_pct"],
                "pillars": data["pillars"],
                "wall_total_s": data["wall_total_s"],
                "avg_wall_tps": data["avg_wall_tps"],
                "peak_item_tps": round(max(ok_tps), 1) if ok_tps else None,
                "median_item_tps": round(sorted(ok_tps)[len(ok_tps) // 2], 1) if ok_tps else None,
                "peak_vram_mib": data["peak_vram_mib"],
                "peak_temp_c": data["peak_temp_c"],
                "peak_power_w": data["peak_power_w"],
                "error_count": data["error_count"],
                "ram_min_gib": round(min(it.get("ram_avail_gib", 99) for it in items if it.get("ram_avail_gib")), 2) if any(it.get("ram_avail_gib") for it in items) else None,
            })
    finally:
        print(f"[{run_id}] Unloading and tearing down server...", flush=True)
        try:
            requests.post(f"http://127.0.0.1:{port}/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(2.5)
        summary["log_highlights"] = inspect_engine_log(eng_log)
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader"],
                text=True, timeout=5,
            ).strip()
            print(f"[{run_id}] Post-teardown GPU: {out}", flush=True)
        except Exception:
            pass
    print(f"[STRESS SUMMARY {run_id}] {json.dumps(summary, ensure_ascii=False)}", flush=True)
    return summary


def main() -> int:
    args = sys.argv[1:]
    if len(args) < 3 or len(args) % 3 != 0:
        print("Usage: run_strata_0177_4e_stress.py <run_id> <cfg_path> <label> [...]", flush=True)
        return 2
    sum_path = RAW_DIR / "strata_0177_4e_stress_summary.json"
    all_res = json.loads(sum_path.read_text(encoding="utf-8")) if sum_path.exists() else []
    for i in range(0, len(args), 3):
        rid, cpath, lbl = args[i], Path(args[i + 1]), args[i + 2]
        res = run_one(rid, cpath, lbl)
        all_res = [x for x in all_res if x.get("run_id") != rid] + [res]
        sum_path.write_text(json.dumps(all_res, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
