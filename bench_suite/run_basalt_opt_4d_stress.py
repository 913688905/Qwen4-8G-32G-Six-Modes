#!/usr/bin/env python3
"""Stage 4d Step 4: Full 30-Item Brutal Continuous Stress Verification + Learned Profile Test.

Runs:
  1. HB8:  D2_MTP_Adapt1_12 (Pure Lossless MTP, 128K, kv=int8, resv=576, w11, adapt 1/12/0.85)
           Also saves learned Chinese+Code+Math+Tools expert profile on QUIT (0 runtime overhead).
  2. HB9:  D4c_DFlash2_Resv1152 (DFlash 2, 128K, kv=int8, spec=5, resv=1152, w11, adapt 64/64/0.70)
           Ultimate 30-item stress gate to prove whether high-reserve + low-swap rescues DFlash 2 on v0.7.1!
  3. HB10 (Adaptive):
           - If HB9 has 0 verify timeouts -> test HB10_DFlash2_Resv896_S5_Adapt64 (+152 GPU experts!)
           - If HB9 has >0 verify timeouts -> test HB10_MTP_Daily_Resv896_Adapt1_12 (upgrade daily S4J!)
  4. D2_LearnedProf: Re-run identical 128K bench_runner.py with HB8's saved Chinese+Code expert profile
           to measure exact cold-start gain vs shipped English RTX 5060 Ti profile!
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
HARNESS = Path(r"<BENCH_DATA_ROOT>\_bench_suite\basalt_harness.py")
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05d_Basalt071深度探針與DFlash2搶救")
RAW_DIR = OUT_DIR / "raw"
LEARNED_PROF = OUT_DIR / "zh_code_learned.prof"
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
        "vram-reserve-mib": 576,
        "pool-workers": 11,
        "checkpoint-pool-mib": 512,
        "ram-reserve-mib": 1024,
        "resident-experts": True,
        "adapt-every": 1,
        "adapt-swaps": 12,
        "adapt-decay": 0.85,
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

    print(f"\n{'='*78}\n>>> STRESS-TESTING {run_id}: {label}\n{'='*78}", flush=True)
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
            requests.post("http://127.0.0.1:18080/unload", json={}, timeout=15, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(2.5)
        kill_tree(proc.pid)
        time.sleep(2.5)
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader"],
                text=True, timeout=5,
            ).strip()
            print(f"[{run_id}] Post-teardown GPU: {out}", flush=True)
        except Exception:
            pass

    txt = eng_log.read_text(encoding="utf-8", errors="replace") if eng_log.exists() else ""
    to_cnt = len(re.findall(r"verify: timed out", txt))
    err_cnt = len(re.findall(r"end=error", txt))
    hits = [float(x) for x in re.findall(r"hit=([0-9.]+)%", txt)]
    accs = [float(x) for x in re.findall(r"acc=([0-9.]+)%", txt)]

    res: dict = {
        "run_id": run_id,
        "label": label,
        "rc": rc,
        "verify_timeouts": to_cnt,
        "end_errors": err_cnt,
        "avg_hit_pct": round(sum(hits) / len(hits), 1) if hits else None,
        "avg_acc_pct": round(sum(accs) / len(accs), 1) if accs else None,
        "overrides": overrides,
    }
    if out_json.exists():
        hd = json.loads(out_json.read_text(encoding="utf-8"))
        items = hd.get("items") or []
        max_item_tps = max((float(x.get("wall_tps") or 0) for x in items), default=0.0)
        res.update({
            "total_pass": hd.get("total_pass"),
            "total_items": hd.get("total_items"),
            "accuracy_pct": hd.get("accuracy_pct"),
            "wall_total_s": hd.get("wall_total_s"),
            "avg_wall_tps": hd.get("avg_wall_tps"),
            "max_item_tps": round(max_item_tps, 1),
            "peak_vram_mib": hd.get("peak_vram_mib"),
            "peak_temp_c": hd.get("peak_temp_c"),
            "peak_power_w": hd.get("peak_power_w"),
            "pillars": hd.get("pillars"),
        })
    print(
        f"<<< STRESS DONE {run_id}: {res.get('total_pass')}/{res.get('total_items')} "
        f"({res.get('accuracy_pct')}%) | avg={res.get('avg_wall_tps')} t/s (peak={res.get('max_item_tps')}) "
        f"| wall={res.get('wall_total_s')}s | Hit={res.get('avg_hit_pct')}% Acc={res.get('avg_acc_pct')}% "
        f"| VRAM={res.get('peak_vram_mib')}MiB {res.get('peak_temp_c')}C/{res.get('peak_power_w')}W "
        f"| TO={to_cnt} end_err={err_cnt}",
        flush=True,
    )
    time.sleep(5)
    return res


def run_bench_learned_profile() -> dict:
    run_id = "D2p_MTP_LearnedProf"
    title = "128K 自學習中文代碼專家榜 (MTP, resv 576, adapt 1/12, w11)"
    overrides = {
        "vram-reserve-mib": 576,
        "pool-workers": 11,
        "adapt-every": 1,
        "adapt-swaps": 12,
        "adapt-decay": 0.85,
        "expert-profile": str(LEARNED_PROF),
    }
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
        "--draft-label", "MTP (spec 8, 106K, LearnedProf)",
        "--context-label", "128K (131072)",
        "--kv-label", "int8 Elastic",
        "--skip-pelican",
    ]
    print(f"\n{'='*78}\n>>> LAUNCHING {run_id}: {title}\n{'='*78}", flush=True)
    r = subprocess.run(cmd, check=False)
    res_path = RAW_DIR / f"{run_id}_bench_results.json"
    log_path = RAW_DIR / f"{run_id}_engine.log"
    out = {"run_id": run_id, "rc": r.returncode}
    if log_path.exists():
        txt = log_path.read_text(encoding="utf-8", errors="replace")
        out["verify_timeouts"] = len(re.findall(r"verify: timed out", txt))
        out["end_errors"] = len(re.findall(r"end=error", txt))
        hits = [float(x) for x in re.findall(r"hit=([0-9.]+)%", txt)]
        out["avg_hit_pct"] = round(sum(hits) / len(hits), 1) if hits else None
    if res_path.exists():
        d = json.loads(res_path.read_text(encoding="utf-8"))
        t = d.get("tests", {})
        out["code_tps"] = (t.get("speed_code") or {}).get("wall_decode_tps")
        out["prose_tps"] = (t.get("speed_prose") or {}).get("wall_decode_tps")
        out["pp20k_tps"] = (t.get("prefill_16k_q4_niah") or {}).get("wall_prefill_tps")
        out["dec20k_tps"] = (t.get("prefill_16k_q4_niah") or {}).get("wall_decode_tps")
        out["q1_tps"] = (t.get("intel_q1_logic") or {}).get("wall_decode_tps")
        out["q2_tps"] = (t.get("intel_q2_debug") or {}).get("wall_decode_tps")
        out["q3_tps"] = (t.get("intel_q3_tool_json") or {}).get("wall_decode_tps")
        out["intel_score"] = (d.get("summary") or {}).get("intel_score")
    print(f"<<< DONE {run_id}: {out}", flush=True)
    return out


def main() -> int:
    summary = {"stress": [], "learned_prof_bench": None}

    if LEARNED_PROF.exists():
        LEARNED_PROF.unlink()

    # 1. HB8: Pure Lossless MTP D2 champion (resv 576, adapt 1/12/0.85, w11) + save learned profile!
    hb8 = run_hard30(
        "HB8_Basalt_D2_MTP_Adapt1_12_R576",
        "Basalt 0.7.1 NVFP4 (128K MTP 無損新王: resv 576, adapt 1/12, w11)",
        {
            "vram-reserve-mib": 576,
            "pool-workers": 11,
            "adapt-every": 1,
            "adapt-swaps": 12,
            "adapt-decay": 0.85,
            "expert-profile-save": str(LEARNED_PROF),
            "expert-profile-save-every": 0,
        },
    )
    summary["stress"].append(hb8)

    # 2. HB9: DFlash 2 High-Reserve Rescue Gate (resv 1152, spec 5, adapt 64/64/0.70, w11)
    hb9 = run_hard30(
        "HB9_Basalt_D4c_DFlash2_R1152_S5",
        "Basalt 0.7.1 NVFP4 (128K DFlash2 高預留搶救: resv 1152, spec 5, adapt 64/64)",
        {
            "drafter": "dflash2",
            "spec": 5,
            "vram-reserve-mib": 1152,
            "pool-workers": 11,
            "adapt-every": 64,
            "adapt-swaps": 64,
            "adapt-decay": 0.70,
        },
    )
    summary["stress"].append(hb9)

    # 3. HB10 (Adaptive):
    if (hb9.get("verify_timeouts") or 0) == 0 and (hb9.get("end_errors") or 0) == 0:
        # DFlash 2 SURVIVED 30 ITEMS WITH ZERO TIMEOUTS!! Push resv 896 + adapt 64/64!
        hb10 = run_hard30(
            "HB10_Basalt_DFlash2_R896_S5_A64",
            "Basalt 0.7.1 NVFP4 (128K DFlash2 進階壓榨: resv 896, spec 5, adapt 64/64)",
            {
                "drafter": "dflash2",
                "spec": 5,
                "vram-reserve-mib": 896,
                "pool-workers": 11,
                "adapt-every": 64,
                "adapt-swaps": 64,
                "adapt-decay": 0.70,
            },
        )
    else:
        # DFlash 2 still timed out -> upgrade Daily Lossless S4J (resv 896) with adapt 1/12 + w11!
        hb10 = run_hard30(
            "HB10_Basalt_Daily_MTP_R896_A1_12",
            "Basalt 0.7.1 NVFP4 (128K 日常無損升級: resv 896, adapt 1/12, w11)",
            {
                "vram-reserve-mib": 896,
                "pool-workers": 11,
                "adapt-every": 1,
                "adapt-swaps": 12,
                "adapt-decay": 0.85,
            },
        )
    summary["stress"].append(hb10)

    # 4. If HB8 wrote the learned profile, test cold-start boost on bench_runner.py!
    if LEARNED_PROF.exists() and LEARNED_PROF.stat().st_size > 1000:
        print(f"\n[INFO] Learned profile saved ({LEARNED_PROF.stat().st_size} bytes)! Running cold-start A/B bench...", flush=True)
        summary["learned_prof_bench"] = run_bench_learned_profile()
    else:
        print(f"\n[INFO] Learned profile not found at {LEARNED_PROF}, skipping learned-prof bench.", flush=True)

    out_json = RAW_DIR / "basalt_4d_stress_summary.json"
    out_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL STRESS VERIFICATIONS DONE! Saved to {out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
