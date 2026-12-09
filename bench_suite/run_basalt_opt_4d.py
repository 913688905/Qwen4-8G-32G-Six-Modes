#!/usr/bin/env python3
"""Stage 4d: Basalt v0.7.1 Hardware-Probed Tuning, High-Reserve DFlash 2 Rescue, and K8V4/K8V5 KV Tests.

All runs strictly enforce:
  - 128K (131,072) context window
  - Identical bench_runner.py test suite (Code / Prose / 4K / 20K NIAH / Q1-Q3)
  - Full GPU VRAM / Temp / Power / RAM / verify-timeout telemetry
  - Clean teardown between runs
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
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05d_Basalt071深度探針與DFlash2搶救")
RAW_DIR = OUT_DIR / "raw"
MODEL_PATH = r"<MODELS_ROOT>\basalt\models\Qwen4-35B-A3B-NVFP4.basalt"
CPP_ENGINE_LOG = Path(r"<USER_PROFILE>\.cache\basalt\d4e8fe9a60f155ce\engine.log")


def make_cfg(engine_overrides: dict) -> dict:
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


def extract_cpp_tail_info(prev_size: int) -> dict:
    info = {}
    if not CPP_ENGINE_LOG.exists():
        return info
    try:
        with open(CPP_ENGINE_LOG, "rb") as fh:
            fh.seek(min(prev_size, CPP_ENGINE_LOG.stat().st_size))
            chunk = fh.read().decode("utf-8", errors="replace")
        m_slots = re.findall(r"expert cache auto:.*?->\s*(\d+)\s+slots", chunk)
        if m_slots:
            info["expert_slots"] = int(m_slots[-1])
        m_free = re.findall(r"(\d+)\s+MiB of VRAM free with everything loaded", chunk)
        if m_free:
            info["post_load_free_vram_mib"] = int(m_free[-1])
        m_warn = re.findall(r"only\s+(\d+)\s+MiB of VRAM free", chunk)
        if m_warn:
            info["low_vram_warn_mib"] = int(m_warn[-1])
        m_kv = re.findall(r"elastic KV:.*", chunk)
        if m_kv:
            info["elastic_kv_line"] = m_kv[0].strip()
    except Exception:
        pass
    return info


def parse_run(run_id: str, prev_cpp_size: int) -> dict:
    res_path = RAW_DIR / f"{run_id}_bench_results.json"
    log_path = RAW_DIR / f"{run_id}_engine.log"
    summary: dict = {"run_id": run_id, "ok": False}
    summary.update(extract_cpp_tail_info(prev_cpp_size))

    if log_path.exists():
        txt = log_path.read_text(encoding="utf-8", errors="replace")
        summary["verify_timeouts"] = len(re.findall(r"verify: timed out", txt))
        summary["end_errors"] = len(re.findall(r"end=error", txt))
        hits = [float(x) for x in re.findall(r"hit=([0-9.]+)%", txt)]
        summary["avg_hit_pct"] = round(sum(hits) / len(hits), 1) if hits else None
        accs = [float(x) for x in re.findall(r"acc=([0-9.]+)%", txt)]
        summary["avg_acc_pct"] = round(sum(accs) / len(accs), 1) if accs else None
        dls = [float(x) for x in re.findall(r"dl=([0-9.]+)", txt)]
        summary["avg_dl"] = round(sum(dls) / len(dls), 2) if dls else None
        m_placed = re.search(r"placed\s+cuda0\s+([0-9.]+GiB)", txt)
        summary["cuda0_placed"] = m_placed.group(1) if m_placed else None
        m_kv = re.search(r"\[server\]\s+kv\s+(.+)", txt)
        summary["kv_line"] = m_kv.group(1).strip() if m_kv else None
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
    prev_cpp = CPP_ENGINE_LOG.stat().st_size if CPP_ENGINE_LOG.exists() else 0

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
    print(f"\n{'='*78}\n>>> LAUNCHING {run_id}: {title}\n{'='*78}", flush=True)
    t0 = time.perf_counter()
    r = subprocess.run(cmd, check=False)
    elapsed = round(time.perf_counter() - t0, 1)
    info = parse_run(run_id, prev_cpp)
    info["rc"] = r.returncode
    info["wall_s"] = elapsed
    info["title"] = title
    info["overrides"] = overrides
    print(
        f"<<< DONE {run_id} (rc={r.returncode}, {elapsed}s): "
        f"Code={info.get('code_tps')} Prose={info.get('prose_tps')} "
        f"20K_PP={info.get('pp20k_tps')}(eng:{info.get('engine_pp20k_tps')}) 20K_Dec={info.get('dec20k_tps')} "
        f"Q1={info.get('q1_tps')} Q2={info.get('q2_tps')} Q3={info.get('q3_tps')} "
        f"Score={info.get('intel_score')} Hit={info.get('avg_hit_pct')}% Acc={info.get('avg_acc_pct')}% DL={info.get('avg_dl')} "
        f"Slots={info.get('expert_slots')} FreeVRAM={info.get('post_load_free_vram_mib')}MiB "
        f"VRAM={info.get('peak_vram_mib')}MiB RAMmin={info.get('min_ram_avail_gib')}G "
        f"T={info.get('peak_temp_c')}C/{info.get('peak_power_w')}W "
        f"TO={info.get('verify_timeouts')} Err={info.get('end_errors')}/{info.get('bench_errors')}",
        flush=True,
    )
    time.sleep(5)
    return info


def main() -> int:
    results = []

    # 1. D1: Probe-suggested MTP adapt 64/256/0.70 + w11 @ resv 576
    results.append(run_one(
        "D1_MTP_Adapt64_256",
        "128K 探針推薦 MTP (adapt 64/256/0.70, w11, resv 576)",
        "MTP (spec 8, 106K)",
        "int8 Elastic",
        {"vram-reserve-mib": 576, "pool-workers": 11, "adapt-every": 64, "adapt-swaps": 256, "adapt-decay": 0.70},
    ))

    # 2. D2: Probe-balanced MTP adapt 1/12/0.85 + w11 @ resv 576 (saves 1.6 GiB RAM!)
    results.append(run_one(
        "D2_MTP_Adapt1_12",
        "128K 小步微調 MTP (adapt 1/12/0.85, w11, resv 576)",
        "MTP (spec 8, 106K)",
        "int8 Elastic",
        {"vram-reserve-mib": 576, "pool-workers": 11, "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85},
    ))

    # 3. D3: DFlash 2 Rescue #1 — high reserve 896 MiB + spec 5 + gentle adapt 1/12/0.85
    d3 = run_one(
        "D3_DFlash2_Resv896_S5",
        "128K 高預留搶救 DFlash2 (resv 896, spec 5, adapt 1/12)",
        "DFlash 2 (spec 5)",
        "int8 Elastic",
        {"drafter": "dflash2", "spec": 5, "vram-reserve-mib": 896, "pool-workers": 11, "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85},
    )
    results.append(d3)

    # 4. D4: DFlash 2 Rescue #2 — high reserve 1024 MiB + spec 6 + gentle adapt 1/12/0.85
    d4 = run_one(
        "D4_DFlash2_Resv1024_S6",
        "128K 穩裕搶救 DFlash2 (resv 1024, spec 6, adapt 1/12)",
        "DFlash 2 (spec 6)",
        "int8 Elastic",
        {"drafter": "dflash2", "spec": 6, "vram-reserve-mib": 1024, "pool-workers": 11, "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85},
    )
    results.append(d4)

    # Adaptive DFlash 2 follow-up:
    d3_clean = (d3.get("verify_timeouts") or 0) == 0 and (d3.get("end_errors") or 0) == 0 and d3.get("ok")
    d4_clean = (d4.get("verify_timeouts") or 0) == 0 and (d4.get("end_errors") or 0) == 0 and d4.get("ok")
    if d4_clean:
        # Push to full spec=8 with 1024 MiB safety margin!
        results.append(run_one(
            "D4b_DFlash2_Resv1024_S8",
            "128K 滿格衝刺 DFlash2 (resv 1024, spec 8, adapt 1/12)",
            "DFlash 2 (spec 8)",
            "int8 Elastic",
            {"drafter": "dflash2", "spec": 8, "vram-reserve-mib": 1024, "pool-workers": 11, "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85},
        ))
    else:
        # Try even safer 1152 MiB + spec 5 + adapt 64/64 (near-zero PCIe contention)
        results.append(run_one(
            "D4c_DFlash2_Resv1152_S5",
            "128K 極穩邊界 DFlash2 (resv 1152, spec 5, adapt 64/64)",
            "DFlash 2 (spec 5)",
            "int8 Elastic",
            {"drafter": "dflash2", "spec": 5, "vram-reserve-mib": 1152, "pool-workers": 11, "adapt-every": 64, "adapt-swaps": 64, "adapt-decay": 0.70},
        ))

    # 5. D5: KV k8v4 probe @ 128K (MTP, resv 576, adapt 1/12)
    results.append(run_one(
        "D5_KV_K8V4_MTP",
        "128K 混合壓縮 KV k8v4 (MTP, resv 576, adapt 1/12)",
        "MTP (spec 8, 106K)",
        "k8v4 Elastic",
        {"kv": "k8v4", "vram-reserve-mib": 576, "pool-workers": 11, "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85},
    ))

    # 6. D6: KV k8v5 probe @ 128K (MTP, resv 576, adapt 1/12)
    results.append(run_one(
        "D6_KV_K8V5_MTP",
        "128K 混合壓縮 KV k8v5 (MTP, resv 576, adapt 1/12)",
        "MTP (spec 8, 106K)",
        "k8v5 Elastic",
        {"kv": "k8v5", "vram-reserve-mib": 576, "pool-workers": 11, "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85},
    ))

    out_json = RAW_DIR / "basalt_4d_summary.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL DONE! Summary written to {out_json}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
