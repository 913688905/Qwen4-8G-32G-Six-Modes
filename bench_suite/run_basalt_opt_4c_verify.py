#!/usr/bin/env python3
"""Stage 4c Step 3: Stress-verify B2_DFlash2_Spec5 on all 30 authoritative hard items
(proving 0-timeout stability + lossless 93.1% accuracy over ~30K continuous generated tokens),
plus 2 targeted 128K boundary probes (B2d resv 448, B2e relaxed-drafting 0.20)."""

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
HARNESS = Path(r"<BENCH_DATA_ROOT>\_bench_suite\basalt_harness.py")
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05c_Basalt071進階壓榨測試")
RAW_DIR = OUT_DIR / "raw"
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
        "drafter": "dflash2",
        "spec": 5,
        "suffix-draft": 3,
        "vram-reserve-mib": 576,
        "pool-workers": 10,
        "checkpoint-pool-mib": 512,
        "ram-reserve-mib": 1024,
        "resident-experts": True,
        "adapt-every": 6,
        "adapt-swaps": 32,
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


def run_hard30_b2() -> dict:
    run_id = "HB5_Basalt_B2_DFlash2_Spec5"
    cfg_path = RAW_DIR / f"{run_id}_cfg.json"
    eng_log = RAW_DIR / f"{run_id}_engine.log"
    out_json = RAW_DIR / f"{run_id}_hard30.json"
    cfg_path.write_text(json.dumps(make_cfg({}), ensure_ascii=False, indent=2), encoding="utf-8")
    if eng_log.exists():
        eng_log.unlink()

    env = dict(os.environ)
    env["PATH"] = CUDA13_DLL_DIR + os.pathsep + env.get("PATH", "")
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"

    print(f"\n{'='*76}\n>>> STRESS-TESTING {run_id} ON ALL 30 AUTHORITATIVE HARD ITEMS (128K)\n{'='*76}", flush=True)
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

        print(f"[HB5] Loaded in {time.perf_counter()-t0:.1f}s. Running hard_bench_30.py...", flush=True)
        bcmd = [
            str(STRATA_PY), str(HARD_BENCH),
            "--base-url", "http://127.0.0.1:18080",
            "--model", "qwen4-35b-nvfp4",
            "--run-id", run_id,
            "--label", "Basalt 0.7.1 NVFP4 (B2: 128K DFlash2 spec5 resv576)",
            "--out", str(out_json),
        ]
        br = subprocess.run(bcmd, check=False)
        rc = br.returncode
    finally:
        print("[HB5] Unloading & tearing down Basalt...", flush=True)
        try:
            requests.post("http://127.0.0.1:18080/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(2.0)

    log_txt = eng_log.read_text(encoding="utf-8", errors="replace") if eng_log.exists() else ""
    timeouts = len(re.findall(r"verify: timed out", log_txt))
    end_errs = len(re.findall(r"end=error", log_txt))
    hits = [float(x) for x in re.findall(r"hit=([0-9.]+)%", log_txt)]
    dls = [float(x) for x in re.findall(r"dl=([0-9.]+)", log_txt)]
    res = {"run_id": run_id, "rc": rc, "verify_timeouts": timeouts, "end_errors": end_errs,
           "avg_hit_pct": round(sum(hits)/len(hits), 1) if hits else None,
           "avg_dl": round(sum(dls)/len(dls), 2) if dls else None}
    if out_json.exists():
        d = json.loads(out_json.read_text(encoding="utf-8"))
        res["total_pass"] = d.get("total_pass")
        res["total_items"] = d.get("total_items")
        res["accuracy_pct"] = d.get("accuracy_pct")
        res["avg_wall_tps"] = d.get("avg_wall_tps")
        res["wall_total_s"] = d.get("wall_total_s")
        res["peak_vram_mib"] = d.get("peak_vram_mib")
        res["peak_temp_c"] = d.get("peak_temp_c")
        res["peak_power_w"] = d.get("peak_power_w")
        # Also compute 29-item unambiguous score (excluding Z01)
        items = d.get("items", [])
        unamb = [x for x in items if x.get("id") != "Z01"]
        res["unamb_pass"] = sum(1 for x in unamb if x.get("passed"))
        res["unamb_total"] = len(unamb)
        res["failed_ids"] = [x.get("id") for x in items if not x.get("passed")]
        res["error_items"] = [x.get("id") for x in items if x.get("error")]
    print(f"<<< HB5 DONE: {json.dumps(res, ensure_ascii=False)}", flush=True)
    time.sleep(5)
    return res


def run_bench_probe(run_id: str, title: str, draft_label: str, overrides: dict) -> dict:
    cfg_path = RAW_DIR / f"input_{run_id}.json"
    cfg_path.write_text(json.dumps(make_cfg(overrides), ensure_ascii=False, indent=2), encoding="utf-8")
    cmd = [
        str(STRATA_PY), str(HARNESS),
        "--config", str(cfg_path),
        "--port", "18080",
        "--out-dir", str(OUT_DIR),
        "--run-id", run_id,
        "--title", title,
        "--engine-label", "Basalt 0.7.1",
        "--quant-label", "NVFP4 (34.38 GB)",
        "--draft-label", draft_label,
        "--context-label", "128K (131072)",
        "--kv-label", "int8 Elastic",
        "--skip-pelican",
    ]
    print(f"\n{'='*76}\n>>> LAUNCHING {run_id}: {title}\n{'='*76}", flush=True)
    t0 = time.perf_counter()
    r = subprocess.run(cmd, check=False)
    elapsed = round(time.perf_counter() - t0, 1)
    log_path = RAW_DIR / f"{run_id}_engine.log"
    res_path = RAW_DIR / f"{run_id}_bench_results.json"
    txt = log_path.read_text(encoding="utf-8", errors="replace") if log_path.exists() else ""
    info = {
        "run_id": run_id, "title": title, "rc": r.returncode, "wall_s": elapsed,
        "verify_timeouts": len(re.findall(r"verify: timed out", txt)),
        "end_errors": len(re.findall(r"end=error", txt)),
    }
    if res_path.exists():
        d = json.loads(res_path.read_text(encoding="utf-8"))
        t = d.get("tests", {})
        info.update({
            "code_tps": (t.get("speed_code") or {}).get("wall_decode_tps"),
            "prose_tps": (t.get("speed_prose") or {}).get("wall_decode_tps"),
            "pp20k_tps": (t.get("prefill_16k_q4_niah") or {}).get("wall_prefill_tps"),
            "dec20k_tps": (t.get("prefill_16k_q4_niah") or {}).get("wall_decode_tps"),
            "q1_tps": (t.get("intel_q1_logic") or {}).get("wall_decode_tps"),
            "q2_tps": (t.get("intel_q2_debug") or {}).get("wall_decode_tps"),
            "q3_tps": (t.get("intel_q3_tool_json") or {}).get("wall_decode_tps"),
            "peak_vram_mib": max((v.get("gpu_peak_vram_mib") or 0) for v in t.values() if isinstance(v, dict)),
            "peak_temp_c": max((v.get("gpu_peak_temp_c") or 0) for v in t.values() if isinstance(v, dict)),
            "peak_power_w": round(max((v.get("gpu_peak_power_w") or 0) for v in t.values() if isinstance(v, dict)), 1),
            "min_ram_avail_gib": round(min(v["ram_avail_gib"] for v in t.values() if isinstance(v, dict) and v.get("ram_avail_gib") is not None), 2),
        })
    print(f"<<< DONE {run_id}: {json.dumps(info, ensure_ascii=False)}", flush=True)
    time.sleep(5)
    return info


def main() -> int:
    out = {}
    out["hb5_hard30"] = run_hard30_b2()
    out["b2d_resv448"] = run_bench_probe(
        "B2d_DFlash2_Spec5_Resv448",
        "128K 無損極壓 DFlash2 (spec 5, resv 448, w10)",
        "DFlash 2 (spec 5)",
        {"vram-reserve-mib": 448},
    )
    out["b2e_relax020"] = run_bench_probe(
        "B2e_DFlash2_Spec5_Relax020",
        "128K 採樣提速 DFlash2 (spec 5, resv 576, relax 0.20)",
        "DFlash 2 (spec 5, relax 0.20)",
        {"vram-reserve-mib": 576, "relaxed-drafting": 0.20},
    )
    p = RAW_DIR / "basalt_4c_verify_summary.json"
    p.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL VERIFY RUNS COMPLETE -> {p}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
