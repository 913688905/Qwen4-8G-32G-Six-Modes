#!/usr/bin/env python3
"""Stage 4c: Basalt v0.7.1 Deep Optimization Showdown (strictly consistent 128K context).

Tests 4 untapped Basalt 0.7.1 levers on identical 128K full bench_runner.py suite:
  - B1  (MTP, vram-reserve 448): lossless VRAM squeeze (+270 GPU expert slots vs S4J 896)
  - B1b (MTP, vram-reserve 320): extreme lossless VRAM squeeze near Windows 256MiB floor
  - B2  (DFlash 2, spec 5, resv 576): rescue lossless DFlash 2 from WDDM 5s verify timeout!
        -> Adaptive follow-up:
           * If B2 has 0 verify timeouts -> test B2c (DFlash 2, spec 6, resv 576) to find ceiling
           * If B2 times out            -> test B2b (DFlash 2, spec 4, resv 640, adapt 8/32)
  - B3  (MTP Turbo Opt: w10 + resv 448 + relaxed-drafting 0.20 + route-prior 0.75)
  - B4  (MTP + kv=nvfp4 @ 128K, resv 448): half-size FP4 KV apples-to-apples vs B1 int8
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STRATA_PY = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\python\python.exe")
HARNESS = Path(r"<BENCH_DATA_ROOT>\_bench_suite\basalt_harness.py")
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05c_Basalt071進階壓榨測試")
RAW_DIR = OUT_DIR / "raw"
MODEL_PATH = r"<MODELS_ROOT>\basalt\models\Qwen4-35B-A3B-NVFP4.basalt"


def make_cfg(engine_overrides: dict) -> dict:
    engine = {
        "kv": "int8",
        "max-context": 131072,
        "ple-io": "direct",
        "drafter": "mtp",
        "spec": 8,
        "suffix-draft": 3,
        "vram-reserve-mib": 896,
        "pool-workers": 10,
        "checkpoint-pool-mib": 512,
        "ram-reserve-mib": 1024,
        "resident-experts": True,
        "adapt-every": 4,
        "adapt-swaps": 48,
        "adapt-decay": 0.8,
    }
    engine.update(engine_overrides)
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


def parse_run(run_id: str) -> dict:
    res_path = RAW_DIR / f"{run_id}_bench_results.json"
    log_path = RAW_DIR / f"{run_id}_engine.log"
    summary: dict = {"run_id": run_id, "ok": False}

    if log_path.exists():
        txt = log_path.read_text(encoding="utf-8", errors="replace")
        summary["verify_timeouts"] = len(re.findall(r"verify: timed out", txt))
        summary["end_errors"] = len(re.findall(r"end=error", txt))
        hits = [float(x) for x in re.findall(r"hit=([0-9.]+)%", txt)]
        summary["avg_hit_pct"] = round(sum(hits) / len(hits), 1) if hits else None
        m_placed = re.search(r"placed\s+cuda0\s+([0-9.]+GiB)", txt)
        summary["cuda0_placed"] = m_placed.group(1) if m_placed else None
        m_kv = re.search(r"\[server\]\s+kv\s+(.+)", txt)
        summary["kv_line"] = m_kv.group(1).strip() if m_kv else None
        # Capture engine-reported prefill 16k
        m_pp16 = re.search(r"pp=20414/0c\s+[0-9.]+s\s+([0-9]+)t/s", txt)
        summary["engine_pp20k_tps"] = int(m_pp16.group(1)) if m_pp16 else None

    if not res_path.exists():
        return summary

    d = json.loads(res_path.read_text(encoding="utf-8"))
    tests = d.get("tests", {})
    summary["ok"] = True
    summary["cold_load_s"] = d.get("cold_load_s")

    def gt(k, f):
        return (tests.get(k) or {}).get(f)

    summary["code_tps"] = gt("speed_code", "wall_decode_tps")
    summary["prose_tps"] = gt("speed_prose", "wall_decode_tps")
    summary["pp4k_tps"] = gt("prefill_4k", "wall_prefill_tps")
    summary["pp20k_tps"] = gt("prefill_16k_q4_niah", "wall_prefill_tps")
    summary["dec20k_tps"] = gt("prefill_16k_q4_niah", "wall_decode_tps")
    summary["q1_tps"] = gt("intel_q1_logic", "wall_decode_tps")
    summary["q2_tps"] = gt("intel_q2_debug", "wall_decode_tps")
    summary["q3_tps"] = gt("intel_q3_tool_json", "wall_decode_tps")

    # Quality score from bench_results
    summary["intel_score"] = d.get("intel_score") or (d.get("summary") or {}).get("intel_score")
    errs = 0
    vrams, temps, pwrs, rams = [], [], [], []
    for k, v in tests.items():
        if not isinstance(v, dict):
            continue
        if v.get("error"):
            errs += 1
        if v.get("gpu_peak_vram_mib"):
            vrams.append(v["gpu_peak_vram_mib"])
        if v.get("gpu_peak_temp_c"):
            temps.append(v["gpu_peak_temp_c"])
        if v.get("gpu_peak_power_w"):
            pwrs.append(v["gpu_peak_power_w"])
        if v.get("ram_avail_gib") is not None:
            rams.append(v["ram_avail_gib"])
    summary["bench_errors"] = errs
    summary["peak_vram_mib"] = max(vrams) if vrams else None
    summary["peak_temp_c"] = max(temps) if temps else None
    summary["peak_power_w"] = round(max(pwrs), 1) if pwrs else None
    summary["min_ram_avail_gib"] = round(min(rams), 2) if rams else None
    return summary


def run_one(run_id: str, title: str, draft_label: str, kv_label: str, overrides: dict) -> dict:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    cfg_path = RAW_DIR / f"input_{run_id}.json"
    cfg_path.write_text(json.dumps(make_cfg(overrides), ensure_ascii=False, indent=2), encoding="utf-8")

    cmd = [
        str(STRATA_PY),
        str(HARNESS),
        "--config", str(cfg_path),
        "--port", "18080",
        "--out-dir", str(OUT_DIR),
        "--run-id", run_id,
        "--title", title,
        "--engine-label", "Basalt 0.7.1",
        "--quant-label", "NVFP4 (34.38 GB)",
        "--draft-label", draft_label,
        "--context-label", "128K (131072)",
        "--kv-label", kv_label,
        "--skip-pelican",
    ]
    print(f"\n{'='*76}\n>>> LAUNCHING {run_id}: {title}\n{'='*76}", flush=True)
    t0 = time.perf_counter()
    r = subprocess.run(cmd, check=False)
    elapsed = round(time.perf_counter() - t0, 1)
    info = parse_run(run_id)
    info["rc"] = r.returncode
    info["wall_s"] = elapsed
    info["title"] = title
    info["overrides"] = overrides
    print(f"<<< DONE {run_id} (rc={r.returncode}, {elapsed}s): "
          f"Code={info.get('code_tps')} Prose={info.get('prose_tps')} "
          f"20K_PP={info.get('pp20k_tps')}(eng:{info.get('engine_pp20k_tps')}) 20K_Dec={info.get('dec20k_tps')} "
          f"Q1={info.get('q1_tps')} Q2={info.get('q2_tps')} Q3={info.get('q3_tps')} "
          f"Score={info.get('intel_score')} Hit={info.get('avg_hit_pct')}% "
          f"VRAM={info.get('peak_vram_mib')}MiB RAMmin={info.get('min_ram_avail_gib')}G "
          f"T={info.get('peak_temp_c')}C/{info.get('peak_power_w')}W "
          f"TO={info.get('verify_timeouts')} Err={info.get('end_errors')}/{info.get('bench_errors')}", flush=True)
    time.sleep(5)
    return info


def main() -> int:
    results = []

    # 1. B1: Pure lossless VRAM reserve squeeze (896 -> 448 MiB)
    results.append(run_one(
        "B1_MTP_Resv448",
        "128K 無損壓顯存 (MTP, resv 448, w10)",
        "MTP (spec 8, 106K)",
        "int8 Elastic",
        {"vram-reserve-mib": 448},
    ))

    # 2. B1b: Extreme lossless VRAM reserve squeeze (448 -> 320 MiB)
    results.append(run_one(
        "B1b_MTP_Resv320",
        "128K 極限無損壓顯存 (MTP, resv 320, w10)",
        "MTP (spec 8, 106K)",
        "int8 Elastic",
        {"vram-reserve-mib": 320},
    ))

    # 3. B2: Rescue DFlash 2 lossless with spec 5 + resv 576
    b2 = run_one(
        "B2_DFlash2_Spec5",
        "128K 無損搶救 DFlash2 (spec 5, resv 576, w10)",
        "DFlash 2 (spec 5)",
        "int8 Elastic",
        {"drafter": "dflash2", "spec": 5, "vram-reserve-mib": 576, "adapt-every": 6, "adapt-swaps": 32},
    )
    results.append(b2)

    # Adaptive DFlash 2 follow-up:
    if (b2.get("verify_timeouts") or 0) == 0 and (b2.get("end_errors") or 0) == 0 and b2.get("ok"):
        # Spec 5 passed with 0 errors! Probe spec 6 ceiling!
        results.append(run_one(
            "B2c_DFlash2_Spec6",
            "128K 無損衝刺 DFlash2 (spec 6, resv 576, w10)",
            "DFlash 2 (spec 6)",
            "int8 Elastic",
            {"drafter": "dflash2", "spec": 6, "vram-reserve-mib": 576, "adapt-every": 6, "adapt-swaps": 32},
        ))
    else:
        # Spec 5 timed out -> fallback to spec 4 conservative!
        results.append(run_one(
            "B2b_DFlash2_Spec4",
            "128K 無損保守 DFlash2 (spec 4, resv 640, adapt 8/32)",
            "DFlash 2 (spec 4)",
            "int8 Elastic",
            {"drafter": "dflash2", "spec": 4, "vram-reserve-mib": 640, "adapt-every": 8, "adapt-swaps": 32},
        ))

    # 4. B3: Turbo Opt (w10 + resv 448 + relaxed-drafting 0.20 + route-prior 0.75)
    results.append(run_one(
        "B3_MTP_Turbo_Resv448",
        "128K 極速優化 (MTP, resv 448, w10, relax 0.20, prior 0.75)",
        "MTP (spec 8, relax 0.20)",
        "int8 Elastic",
        {"vram-reserve-mib": 448, "relaxed-drafting": 0.20, "route-prior": 0.75},
    ))

    # 5. B4: KV NVFP4 @ 128K apples-to-apples vs B1 int8
    results.append(run_one(
        "B4_KV_NVFP4_128K",
        "128K FP4 KV對照 (MTP, kv=nvfp4, resv 448, w10)",
        "MTP (spec 8, 106K)",
        "nvfp4 Elastic",
        {"kv": "nvfp4", "vram-reserve-mib": 448},
    ))

    out_json = RAW_DIR / "basalt_4c_summary.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL DONE! Summary written to {out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
