#!/usr/bin/env python3
"""Experiment 2: Strata 0.1.75.1 212 MiB DFlash2 Q4 vs Q2_0 MTP (+ CJK draft_vocab.bin).

Tests both UD-IQ4_XS (PIN=0, 16.2G) and UD-IQ3_XXS (Pinned 12.0G) with:
  1) 212 MiB DFlash2 Q4_0 selector pack (tap=block-input, --spec 6 --draft-conf 0.55)
  2) Q2_0 MTP + CJK draft_vocab.bin (106,299 IDs, 2.34x smaller draft head)
Runs FULL 4-item + 16K prefill suite (--skip-pelican) to verify 0 WDDM timeouts and exact 16K prefill!
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STRATA_PY = r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\python\python.exe"
HARNESS = r"<BENCH_DATA_ROOT>\_bench_suite\strata_harness.py"
DRAFT_VOCAB_SRC = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\data\draft_vocab.bin")
MTP_ORIG = Path(r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b\mtp-rt-q2")
MTP_VOCAB_DIR = Path(r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b\mtp-rt-q2-vocab")
DF2_PACK = r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b\dflash2-selector-q4.pack"

BASE_IQ4 = Path(r"<BENCH_DATA_ROOT>\03_Phase3_UD-IQ4_XS黃金4bit\raw\S3V2_IQ4_128K_448_launch_config.json")
BASE_IQ3 = Path(r"<BENCH_DATA_ROOT>\04_Phase4_ISTA_GSQ-RCO_IQ3\raw\S3V2_IQ3_128K_640_launch_config.json")

OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05b_Strata破牆優化與權威30題橫評")
RAW_DIR = OUT_DIR / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)


def prepare_mtp_vocab_dir() -> None:
    MTP_VOCAB_DIR.mkdir(parents=True, exist_ok=True)
    for fn in ("dense.bin", "dense.txt", "experts.bin"):
        src = MTP_ORIG / fn
        dst = MTP_VOCAB_DIR / fn
        if src.exists() and (not dst.exists() or dst.stat().st_size != src.stat().st_size):
            shutil.copy2(src, dst)
    dv_dst = MTP_VOCAB_DIR / "draft_vocab.bin"
    if not dv_dst.exists() or dv_dst.stat().st_size != DRAFT_VOCAB_SRC.stat().st_size:
        shutil.copy2(DRAFT_VOCAB_SRC, dv_dst)
    print(f"[PREP] Prepared {MTP_VOCAB_DIR} with draft_vocab.bin ({dv_dst.stat().st_size} B)", flush=True)


def set_arg(arg_list: list[str], flag: str, val: str | None) -> list[str]:
    out = []
    i = 0
    found = False
    while i < len(arg_list):
        if arg_list[i] == flag:
            found = True
            if val is not None:
                out.extend([flag, val])
            i += 2 if (i + 1 < len(arg_list) and not arg_list[i + 1].startswith("--")) else 1
        else:
            out.append(arg_list[i])
            i += 1
    if not found and val is not None:
        out.extend([flag, val])
    return out


def make_cfg(
    base_path: Path,
    run_id: str,
    vram_resv: int,
    res_budget: float,
    env_overrides: dict[str, str],
    drafter: str,  # "dflash2" | "mtp_vocab" | "mtp_full"
    spec: int = 4,
    draft_conf: float | None = None,
) -> Path:
    cfg = json.loads(base_path.read_text(encoding="utf-8-sig"))
    for key in ("args", "args_written", "args_derived", "user_args"):
        if key in cfg and isinstance(cfg[key], list):
            lst = list(cfg[key])
            lst = set_arg(lst, "--vram-reserve-mib", str(vram_resv))
            lst = set_arg(lst, "--resident-budget-gib", str(res_budget))
            lst = set_arg(lst, "--adapt-async", "1")
            lst = set_arg(lst, "--spec", str(spec))
            if draft_conf is not None:
                lst = set_arg(lst, "--draft-conf", str(draft_conf))
            else:
                lst = set_arg(lst, "--draft-conf", None)
            cfg[key] = lst

    if drafter == "dflash2":
        cfg["drafting"] = "dflash2"
        cfg["qwen4_mtp_mode"] = "off"
        cfg["dflash2"] = {
            "pack": DF2_PACK,
            "family": "qwen4",
            "tap": "block-input",
        }
        cfg["backend"] = "cuda"
    elif drafter == "mtp_vocab":
        cfg["drafting"] = "off"
        cfg["qwen4_mtp"] = str(MTP_VOCAB_DIR)
        cfg["qwen4_mtp_mode"] = "on"
        cfg["qwen4_mtp_spec"] = spec
        cfg.pop("dflash2", None)
    else:
        cfg["drafting"] = "off"
        cfg["qwen4_mtp"] = str(MTP_ORIG)
        cfg["qwen4_mtp_mode"] = "on"
        cfg["qwen4_mtp_spec"] = spec
        cfg.pop("dflash2", None)

    env = dict(cfg.get("env") or {})
    env.update(env_overrides)
    cfg["env"] = env
    p = RAW_DIR / f"{run_id}_base_cfg.json"
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def inspect_log(log_path: Path) -> dict:
    if not log_path.exists():
        return {}
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    hl = {}
    for pat, key in [
        (r"expert cache (\d+) slots,\s*([\d.]+)\s*GiB", "gpu_slots"),
        (r"(\d+) of the prompt path's (\d+) lendable slots", "lend_slots"),
        (r"(?:strata mtp:|dflash2[^\r\n]*loaded|drafter[^\r\n]*MiB)[^\r\n]*", "drafter_line"),
        (r"draft vocab[^\r\n]*", "draft_vocab_line"),
        (r"--adapt-async 1[^\r\n]*", "adapt_async_line"),
        (r"(\d+) MiB of VRAM free with everything loaded", "vram_free_loaded"),
    ]:
        ms = re.findall(pat, txt, re.I)
        if ms:
            hl[key] = ms[-1] if isinstance(ms[-1], str) else str(ms[-1])
    blobs = [int(x) for x in re.findall(r"(\d+) blob reads from the file", txt)]
    hl["total_file_blobs"] = sum(blobs)
    hl["verify_timeouts"] = len(re.findall(r"timed out|timeout", txt, re.I))
    return hl


def run_one(
    run_id: str,
    title: str,
    base_path: Path,
    quant_label: str,
    draft_label: str,
    vram_resv: int,
    res_budget: float,
    env_overrides: dict[str, str],
    drafter: str,
    spec: int = 4,
    draft_conf: float | None = None,
    speed_only: bool = False,
) -> dict:
    print(f"\n==================== {run_id}: {title} ====================", flush=True)
    cfg_path = make_cfg(base_path, run_id, vram_resv, res_budget, env_overrides, drafter, spec, draft_conf)
    cmd = [
        STRATA_PY, HARNESS,
        "--config", str(cfg_path),
        "--port", "18080",
        "--out-dir", str(OUT_DIR),
        "--run-id", run_id,
        "--title", title,
        "--engine-label", "Strata 0.1.75.1",
        "--quant-label", quant_label,
        "--draft-label", draft_label,
        "--context-label", "128K (res 20K)",
        "--kv-label", "int8",
        "--skip-pelican",
    ]
    if speed_only:
        cmd.append("--speed-only")
    t0 = time.perf_counter()
    rc = subprocess.run(cmd, check=False).returncode
    dt = round(time.perf_counter() - t0, 1)

    res_path = RAW_DIR / f"{run_id}_bench_results.json"
    eng_log = RAW_DIR / f"{run_id}_engine.log"
    hl = inspect_log(eng_log)

    summary = {"run_id": run_id, "title": title, "rc": rc, "wall_s": dt, "highlights": hl}
    if res_path.exists():
        br = json.loads(res_path.read_text(encoding="utf-8"))
        t = br.get("tests", {})
        vrams, temps, pwrs, rams = [], [], [], []
        for v in t.values():
            if isinstance(v, dict):
                if v.get("gpu_peak_vram_mib"): vrams.append(v["gpu_peak_vram_mib"])
                if v.get("gpu_peak_temp_c"): temps.append(v["gpu_peak_temp_c"])
                if v.get("gpu_peak_power_w"): pwrs.append(v["gpu_peak_power_w"])
                if v.get("ram_avail_gib"): rams.append(v["ram_avail_gib"])
        summary["metrics"] = {
            "cold_s": br.get("cold_load_s"),
            "code_tps": (t.get("speed_code", {}).get("engine_stats") or {}).get("engine_decode_tps") or t.get("speed_code", {}).get("wall_decode_tps"),
            "code_acc": (t.get("speed_code", {}).get("engine_stats") or {}).get("draft_accept_pct"),
            "code_hit": (t.get("speed_code", {}).get("engine_stats") or {}).get("gpu_cache_hit_pct"),
            "prose_tps": (t.get("speed_prose", {}).get("engine_stats") or {}).get("engine_decode_tps") or t.get("speed_prose", {}).get("wall_decode_tps"),
            "prose_acc": (t.get("speed_prose", {}).get("engine_stats") or {}).get("draft_accept_pct"),
            "prose_hit": (t.get("speed_prose", {}).get("engine_stats") or {}).get("gpu_cache_hit_pct"),
            "pf4k_tps": (t.get("prefill_4k", {}).get("engine_stats") or {}).get("engine_prefill_tps"),
            "pf16k_tps": (t.get("prefill_16k", {}).get("engine_stats") or {}).get("engine_prefill_tps"),
            "pf16k_disk_mb": t.get("prefill_16k", {}).get("os_disk_read_mb"),
            "q1_tps": (t.get("intel_q1_logic", {}).get("engine_stats") or {}).get("engine_decode_tps"),
            "q2_tps": (t.get("intel_q2_debug", {}).get("engine_stats") or {}).get("engine_decode_tps"),
            "q3_tps": (t.get("intel_q3_tool_json", {}).get("engine_stats") or {}).get("engine_decode_tps"),
            "intel_score": br.get("intelligence_total"),
            "vram_peak_mib": max(vrams) if vrams else None,
            "ram_min_gib": min(rams) if rams else None,
            "temp_max_c": max(temps) if temps else None,
            "power_max_w": max(pwrs) if pwrs else None,
        }
    print(f"[SUMMARY {run_id}] rc={rc} dt={dt}s | {json.dumps(summary.get('metrics'), ensure_ascii=False)}", flush=True)
    print(f"[LOG HL  {run_id}] {json.dumps(hl, ensure_ascii=False)}", flush=True)
    time.sleep(3)
    return summary


def main() -> int:
    prepare_mtp_vocab_dir()
    iq4_env = {
        "STRATA_RESIDENT_PIN": "0",
        "STRATA_RAM_KEEP_GIB": "1",
        "STRATA_RESIDENT_HEADROOM_GIB": "1",
    }
    iq3_env = {
        "STRATA_RAM_KEEP_GIB": "4",
        "STRATA_RESIDENT_HEADROOM_GIB": "4",
    }

    runs = [
        # 1. UD-IQ4_XS + 212 MiB DFlash2 Q4 (spec 6, conf 0.55) FULL
        dict(
            run_id="E2A_IQ4_DFLASH2_6",
            title="UD-IQ4_XS 128K | PIN=0 16.2G + DFlash2 Q4 (212 MiB, spec 6)",
            base_path=BASE_IQ4,
            quant_label="UD-IQ4_XS",
            draft_label="DFlash2 Q4_0 (212 MiB)",
            vram_resv=512,
            res_budget=16.2,
            env_overrides=iq4_env,
            drafter="dflash2",
            spec=6,
            draft_conf=0.55,
            speed_only=False,
        ),
        # 2. UD-IQ4_XS + Q2_0 MTP + CJK draft_vocab.bin FULL (also verifies E1C full 16K + Q1-Q4!)
        dict(
            run_id="E2B_IQ4_MTP_VOCAB_FULL",
            title="UD-IQ4_XS 128K | PIN=0 16.2G + Q2_0 MTP + CJK draft_vocab",
            base_path=BASE_IQ4,
            quant_label="UD-IQ4_XS",
            draft_label="Q2_0 MTP + CJK vocab",
            vram_resv=448,
            res_budget=16.2,
            env_overrides=iq4_env,
            drafter="mtp_vocab",
            spec=4,
            speed_only=False,
        ),
        # 3. UD-IQ4_XS Daily (resv 1024) + PIN=0 16.2G + Q2_0 MTP + CJK vocab (check daily headroom!)
        dict(
            run_id="E2C_IQ4_DAILY_1024",
            title="UD-IQ4_XS 128K Daily (resv 1024) | PIN=0 16.2G + MTP vocab",
            base_path=BASE_IQ4,
            quant_label="UD-IQ4_XS",
            draft_label="Q2_0 MTP + CJK vocab",
            vram_resv=1024,
            res_budget=16.2,
            env_overrides=iq4_env,
            drafter="mtp_vocab",
            spec=4,
            speed_only=True,
        ),
        # 4. UD-IQ3_XXS + 212 MiB DFlash2 Q4 (spec 6, conf 0.55) FULL
        dict(
            run_id="E2D_IQ3_DFLASH2_6",
            title="UD-IQ3_XXS 128K | Pinned 12G + DFlash2 Q4 (212 MiB, spec 6)",
            base_path=BASE_IQ3,
            quant_label="UD-IQ3_XXS",
            draft_label="DFlash2 Q4_0 (212 MiB)",
            vram_resv=640,
            res_budget=12.0,
            env_overrides=iq3_env,
            drafter="dflash2",
            spec=6,
            draft_conf=0.55,
            speed_only=False,
        ),
        # 5. UD-IQ3_XXS + Q2_0 MTP + CJK draft_vocab.bin FULL
        dict(
            run_id="E2E_IQ3_MTP_VOCAB_FULL",
            title="UD-IQ3_XXS 128K | Pinned 12G + Q2_0 MTP + CJK draft_vocab",
            base_path=BASE_IQ3,
            quant_label="UD-IQ3_XXS",
            draft_label="Q2_0 MTP + CJK vocab",
            vram_resv=640,
            res_budget=12.0,
            env_overrides=iq3_env,
            drafter="mtp_vocab",
            spec=4,
            speed_only=False,
        ),
    ]

    all_sums = [run_one(**r) for r in runs]
    out_sum = RAW_DIR / "exp2_summary.json"
    out_sum.write_text(json.dumps(all_sums, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[DONE] Saved {out_sum}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
