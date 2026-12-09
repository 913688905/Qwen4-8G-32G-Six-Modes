#!/usr/bin/env python3
"""Stage 4c Step 3b: Full 30-Item Authoritative Hard Stress Verification on Basalt MTP Champions:
  - HB6: B1_MTP_Resv448 (Pure Lossless, 128K, kv=int8, mtp, spec=8, resv=448, w10)
    -> Auto-fallback HB6b (resv=576) if HB6 hits ANY verify timeout over 30 items!
  - HB7: B3_MTP_Turbo_Resv448 (Turbo, 128K, kv=int8, mtp, spec=8, resv=448, w10, relax=0.20, prior=0.75)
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

STRATA_PY = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\python\python.exe")
BASALT_ROOT = Path(r"<BASALT_ROOT>")
BASALT_EXE = BASALT_ROOT / "bin" / "basalt.exe"
CUDA13_DLL_DIR = r"<USER_PROFILE>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.75.1-windows-x86_64-cuda-cuda13"
HARD_BENCH = Path(r"<BENCH_DATA_ROOT>\_bench_suite\hard_bench_30.py")
RAW_DIR = Path(r"<BENCH_DATA_ROOT>\05c_Basalt071進階壓榨測試\raw")
MODEL_PATH = r"<MODELS_ROOT>\basalt\models\Qwen4-35B-A3B-NVFP4.basalt"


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


def make_cfg(overrides: dict) -> dict:
    engine = {
        "kv": "int8",
        "max-context": 131072,
        "ple-io": "direct",
        "drafter": "mtp",
        "spec": 8,
        "suffix-draft": 3,
        "vram-reserve-mib": 448,
        "pool-workers": 10,
        "checkpoint-pool-mib": 512,
        "ram-reserve-mib": 1024,
        "resident-experts": True,
        "adapt-every": 4,
        "adapt-swaps": 48,
        "adapt-decay": 0.8,
    }
    engine.update(overrides)
    return {
        "version": 2,
        "models": [
            {
                "model": MODEL_PATH,
                "alias": "qwen4-35b-nvfp4",
                "max-running": 1,
                "fit-max-tokens": True,
                "idle-unload": 300,
                "reasoning-effort": "low",
            }
        ],
        "engine": engine,
        "server": {
            "host": "127.0.0.1",
            "port": 18080,
            "request-lines": True,
            "totals-file": "off",
        },
    }


def run_hard30(run_id: str, label: str, overrides: dict) -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    cfg_path = RAW_DIR / f"{run_id}_cfg.json"
    eng_log = RAW_DIR / f"{run_id}_engine.log"
    out_json = RAW_DIR / f"{run_id}_hard30.json"
    cfg_path.write_text(json.dumps(make_cfg(overrides), ensure_ascii=False, indent=2), encoding="utf-8")
    if eng_log.exists():
        eng_log.unlink()

    env = dict(os.environ)
    env["PATH"] = CUDA13_DLL_DIR + os.pathsep + env.get("PATH", "")
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"

    print(f"\n{'='*76}\n>>> STRESS-TESTING {run_id}: {label}\n{'='*76}", flush=True)
    t0 = time.perf_counter()
    with open(eng_log, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(
            [str(BASALT_EXE), "serve", "--config", str(cfg_path), "--python", str(STRATA_PY)],
            cwd=str(BASALT_ROOT), env=env, stdout=lf, stderr=subprocess.STDOUT,
        )

    rc = 1
    try:
        deadline = t0 + 180
        loaded = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Basalt exited early rc={proc.returncode}")
            try:
                r = requests.get("http://127.0.0.1:18080/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200 and r.json().get("loaded") is True:
                    loaded = True
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded:
            raise TimeoutError("Basalt failed to load within 180s")

        print(f"[{run_id}] Loaded in {time.perf_counter()-t0:.1f}s. Running hard_bench_30.py...", flush=True)
        bcmd = [
            str(STRATA_PY), str(HARD_BENCH),
            "--base-url", "http://127.0.0.1:18080",
            "--model", "qwen4-35b-nvfp4",
            "--run-id", run_id,
            "--label", label,
            "--out", str(out_json),
        ]
        br = subprocess.run(bcmd, check=False)
        rc = br.returncode
    finally:
        print(f"[{run_id}] Unloading & tearing down Basalt...", flush=True)
        try:
            requests.post("http://127.0.0.1:18080/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(2.5)
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader"],
                text=True, timeout=5
            ).strip()
            print(f"[{run_id}] Post-teardown GPU: {out}", flush=True)
        except Exception:
            pass

    log_txt = eng_log.read_text(encoding="utf-8", errors="replace") if eng_log.exists() else ""
    timeouts = len(re.findall(r"verify: timed out", log_txt))
    end_errs = len(re.findall(r"end=error", log_txt))
    hits = [float(x) for x in re.findall(r"hit=([0-9.]+)%", log_txt)]
    dls = [float(x) for x in re.findall(r"dl=([0-9.]+)", log_txt)]
    res = {
        "run_id": run_id, "label": label, "rc": rc,
        "verify_timeouts": timeouts, "end_errors": end_errs,
        "avg_hit_pct": round(sum(hits)/len(hits), 1) if hits else None,
        "avg_dl": round(sum(dls)/len(dls), 2) if dls else None,
    }
    if out_json.exists():
        d = json.loads(out_json.read_text(encoding="utf-8"))
        items = d.get("items", [])
        unamb = [x for x in items if x.get("id") != "Z01"]
        res.update({
            "total_pass": d.get("total_pass"),
            "total_items": d.get("total_items"),
            "accuracy_pct": d.get("accuracy_pct"),
            "unamb_pass": sum(1 for x in unamb if x.get("passed")),
            "unamb_total": len(unamb),
            "avg_wall_tps": d.get("avg_wall_tps"),
            "wall_total_s": d.get("wall_total_s"),
            "peak_vram_mib": d.get("peak_vram_mib"),
            "peak_temp_c": d.get("peak_temp_c"),
            "peak_power_w": d.get("peak_power_w"),
            "failed_ids": [x.get("id") for x in items if not x.get("passed")],
            "error_items": [x.get("id") for x in items if x.get("error")],
        })
    print(f"<<< {run_id} DONE: {json.dumps(res, ensure_ascii=False)}", flush=True)
    time.sleep(5)
    return res


def main() -> int:
    results = {}
    hb6 = run_hard30(
        "HB6_Basalt_B1_MTP_Resv448",
        "Basalt 0.7.1 NVFP4 (B1: 128K MTP resv448 w10 Lossless)",
        {"vram-reserve-mib": 448},
    )
    results["hb6_b1_resv448"] = hb6

    if (hb6.get("verify_timeouts") or 0) > 0 or (hb6.get("end_errors") or 0) > 0:
        results["hb6b_b1_resv576"] = run_hard30(
            "HB6b_Basalt_B1_MTP_Resv576",
            "Basalt 0.7.1 NVFP4 (B1c: 128K MTP resv576 w10 Safe Lossless)",
            {"vram-reserve-mib": 576},
        )
        turbo_resv = 576
    else:
        turbo_resv = 448

    results["hb7_b3_turbo"] = run_hard30(
        "HB7_Basalt_B3_MTP_Turbo",
        f"Basalt 0.7.1 NVFP4 (B3: 128K MTP resv{turbo_resv} w10 relax0.20 prior0.75)",
        {"vram-reserve-mib": turbo_resv, "relaxed-drafting": 0.20, "route-prior": 0.75},
    )

    out_p = RAW_DIR / "basalt_4c_mtp_hard30_summary.json"
    out_p.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL MTP HARD30 VERIFICATIONS COMPLETE -> {out_p}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
