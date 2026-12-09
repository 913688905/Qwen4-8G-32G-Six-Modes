#!/usr/bin/env python3
"""Experiment 1: Strata 0.1.75.1 Zero-Download Hidden Breakthrough Sweep.

Tests:
  - STRATA_RESIDENT_PIN=0 (breaks Windows 14.5 GiB pinned-RAM cliff!)
  - STRATA_ADAPT_OVERLAP_RESIDENT=1 (unlocks overlapped adaptive swaps in resident RAM mode)
  - --mtp-draft-vocab (2.34x smaller MTP draft head with 100% CJK + EN/Code coverage)
  - Higher --resident-budget-gib on UD-IQ4_XS (15.0 / 16.2 GiB) & UD-IQ3_XXS (13.8 GiB)
"""

from __future__ import annotations

import copy
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STRATA_PY = r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\python\python.exe"
HARNESS = r"<BENCH_DATA_ROOT>\_bench_suite\strata_harness.py"
DRAFT_VOCAB = r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\data\draft_vocab.bin"

BASE_IQ4 = Path(r"<BENCH_DATA_ROOT>\03_Phase3_UD-IQ4_XS黃金4bit\raw\S3V2_IQ4_128K_448_launch_config.json")
BASE_IQ3 = Path(r"<BENCH_DATA_ROOT>\04_Phase4_ISTA_GSQ-RCO_IQ3\raw\S3V2_IQ3_128K_640_launch_config.json")

OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05b_Strata破牆優化與權威30題橫評")
RAW_DIR = OUT_DIR / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)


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
    use_draft_vocab: bool = False,
) -> Path:
    cfg = json.loads(base_path.read_text(encoding="utf-8-sig"))
    for key in ("args", "args_written", "args_derived", "user_args"):
        if key in cfg and isinstance(cfg[key], list):
            lst = list(cfg[key])
            lst = set_arg(lst, "--vram-reserve-mib", str(vram_resv))
            lst = set_arg(lst, "--resident-budget-gib", str(res_budget))
            lst = set_arg(lst, "--adapt-async", "1")
            if use_draft_vocab:
                lst = set_arg(lst, "--mtp-draft-vocab", DRAFT_VOCAB)
            else:
                lst = set_arg(lst, "--mtp-draft-vocab", None)
            cfg[key] = lst
    ls = list(cfg.get("launch_set") or [])
    if use_draft_vocab and "--mtp-draft-vocab" not in ls:
        ls.append("--mtp-draft-vocab")
    cfg["launch_set"] = ls
    env = dict(cfg.get("env") or {})
    env.update(env_overrides)
    cfg["env"] = env
    p = RAW_DIR / f"{run_id}_base_cfg.json"
    p.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return p


def inspect_log_highlights(log_path: Path) -> dict:
    if not log_path.exists():
        return {}
    txt = log_path.read_text(encoding="utf-8", errors="replace")
    hl = {}
    for pat, key in [
        (r"expert cache (\d+) slots,\s*([\d.]+)\s*GiB", "gpu_slots"),
        (r"mapped.*cache complement ready:([^\r\n]+)", "ram_complement"),
        (r"(\d+) of the prompt path's (\d+) lendable slots", "lend_slots"),
        (r"--adapt-async 1[^\r\n]*", "adapt_async_line"),
        (r"adaptive overlap:[^\r\n]*", "adapt_overlap_line"),
        (r"the file tier reads[^\r\n]*", "file_tier_lines"),
        (r"draft vocab[^\r\n]*", "draft_vocab_line"),
        (r"(\d+) MiB of VRAM free with everything loaded", "vram_free_loaded"),
        (r"resident RAM mode:([^\r\n]+)", "resident_mode_line"),
    ]:
        ms = re.findall(pat, txt, re.I)
        if ms:
            hl[key] = ms[-1] if isinstance(ms[-1], str) else str(ms[-1])
    blobs = [int(x) for x in re.findall(r"(\d+) blob reads from the file", txt)]
    hl["total_file_blobs"] = sum(blobs)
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
    use_draft_vocab: bool,
    speed_only: bool = True,
) -> dict:
    print(f"\n==================== {run_id}: {title} ====================", flush=True)
    cfg_path = make_cfg(base_path, run_id, vram_resv, res_budget, env_overrides, use_draft_vocab)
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
    hl = inspect_log_highlights(eng_log)

    summary = {"run_id": run_id, "title": title, "rc": rc, "wall_s": dt, "highlights": hl}
    if res_path.exists():
        data = json.loads(res_path.read_text(encoding="utf-8"))
        t = data.get("tests", {})
        hw = data.get("hardware_summary", {})
        summary["metrics"] = {
            "cold_s": data.get("cold_load_s"),
            "code_tps": (t.get("speed_code", {}).get("engine_stats") or {}).get("engine_decode_tps") or t.get("speed_code", {}).get("wall_decode_tps"),
            "code_acc": (t.get("speed_code", {}).get("engine_stats") or {}).get("draft_accept_pct"),
            "code_hit": (t.get("speed_code", {}).get("engine_stats") or {}).get("gpu_cache_hit_pct"),
            "prose_tps": (t.get("speed_prose", {}).get("engine_stats") or {}).get("engine_decode_tps") or t.get("speed_prose", {}).get("wall_decode_tps"),
            "prose_acc": (t.get("speed_prose", {}).get("engine_stats") or {}).get("draft_accept_pct"),
            "prose_hit": (t.get("speed_prose", {}).get("engine_stats") or {}).get("gpu_cache_hit_pct"),
            "pf4k_tps": (t.get("prefill_4k", {}).get("engine_stats") or {}).get("engine_prefill_tps"),
            "pf16k_tps": (t.get("prefill_16k", {}).get("engine_stats") or {}).get("engine_prefill_tps"),
            "pf16k_disk_mb": t.get("prefill_16k", {}).get("os_disk_read_mb"),
            "vram_peak_mib": hw.get("peak_vram_mib"),
            "ram_min_gib": hw.get("min_ram_avail_gib"),
            "temp_max_c": hw.get("peak_temp_c"),
            "power_max_w": hw.get("peak_power_w"),
            "intel_score": data.get("intelligence_total"),
        }
    print(f"[SUMMARY {run_id}] rc={rc} dt={dt}s | metrics={json.dumps(summary.get('metrics'), ensure_ascii=False)}", flush=True)
    print(f"[LOG HL  {run_id}] {json.dumps(hl, ensure_ascii=False)}", flush=True)
    time.sleep(3)
    return summary


def main() -> int:
    runs = [
        # 1. UD-IQ4_XS + STRATA_RESIDENT_PIN=0 + 15.0G budget (breaks 14.5G pinned wall!)
        dict(
            run_id="E1A_IQ4_PIN0_15G",
            title="UD-IQ4_XS 128K | RESIDENT_PIN=0 + 15.0G + async",
            base_path=BASE_IQ4,
            quant_label="UD-IQ4_XS",
            draft_label="Q2_0 MTP (full vocab)",
            vram_resv=512,
            res_budget=15.0,
            env_overrides={
                "STRATA_RESIDENT_PIN": "0",
                "STRATA_RAM_KEEP_GIB": "2",
                "STRATA_RESIDENT_HEADROOM_GIB": "2",
            },
            use_draft_vocab=False,
            speed_only=True,
        ),
        # 2. UD-IQ4_XS + PIN=0 + ADAPT_OVERLAP_RESIDENT=1 + CJK draft_vocab
        dict(
            run_id="E1B_IQ4_PIN0_OVL_VOCAB",
            title="UD-IQ4_XS 128K | PIN=0 + OVERLAP_RESIDENT=1 + draft_vocab",
            base_path=BASE_IQ4,
            quant_label="UD-IQ4_XS",
            draft_label="Q2_0 MTP + CJK vocab",
            vram_resv=512,
            res_budget=15.0,
            env_overrides={
                "STRATA_RESIDENT_PIN": "0",
                "STRATA_ADAPT_OVERLAP_RESIDENT": "1",
                "STRATA_RAM_KEEP_GIB": "2",
                "STRATA_RESIDENT_HEADROOM_GIB": "2",
            },
            use_draft_vocab=True,
            speed_only=True,
        ),
        # 3. UD-IQ4_XS + PIN=0 + 16.2G (try covering lend slots too!) + resv 448 + OVL + vocab
        dict(
            run_id="E1C_IQ4_PIN0_162G_OVL_VOCAB",
            title="UD-IQ4_XS 128K | PIN=0 + 16.2G (lend cover) + OVL + vocab",
            base_path=BASE_IQ4,
            quant_label="UD-IQ4_XS",
            draft_label="Q2_0 MTP + CJK vocab",
            vram_resv=448,
            res_budget=16.2,
            env_overrides={
                "STRATA_RESIDENT_PIN": "0",
                "STRATA_ADAPT_OVERLAP_RESIDENT": "1",
                "STRATA_RAM_KEEP_GIB": "1",
                "STRATA_RESIDENT_HEADROOM_GIB": "1",
            },
            use_draft_vocab=True,
            speed_only=True,
        ),
        # 4. UD-IQ3_XXS Extreme (resv 640, pinned 12G) + OVERLAP_RESIDENT=1 + CJK draft_vocab
        dict(
            run_id="E1D_IQ3_OVL_VOCAB_640",
            title="UD-IQ3_XXS 128K (resv 640) | Pinned 12G + OVL + vocab",
            base_path=BASE_IQ3,
            quant_label="UD-IQ3_XXS",
            draft_label="Q2_0 MTP + CJK vocab",
            vram_resv=640,
            res_budget=12.0,
            env_overrides={
                "STRATA_ADAPT_OVERLAP_RESIDENT": "1",
                "STRATA_RAM_KEEP_GIB": "4",
                "STRATA_RESIDENT_HEADROOM_GIB": "4",
            },
            use_draft_vocab=True,
            speed_only=True,
        ),
        # 5. UD-IQ3_XXS Extreme (resv 640) + PIN=0 + 13.8G (full lend cover) + OVL + vocab
        dict(
            run_id="E1E_IQ3_PIN0_138G_OVL_VOCAB",
            title="UD-IQ3_XXS 128K (resv 640) | PIN=0 + 13.8G + OVL + vocab",
            base_path=BASE_IQ3,
            quant_label="UD-IQ3_XXS",
            draft_label="Q2_0 MTP + CJK vocab",
            vram_resv=640,
            res_budget=13.8,
            env_overrides={
                "STRATA_RESIDENT_PIN": "0",
                "STRATA_ADAPT_OVERLAP_RESIDENT": "1",
                "STRATA_RAM_KEEP_GIB": "2",
                "STRATA_RESIDENT_HEADROOM_GIB": "2",
            },
            use_draft_vocab=True,
            speed_only=True,
        ),
        # 6. UD-IQ3_XXS Daily (resv 1024, pinned 12G) + OVERLAP_RESIDENT=1 + CJK draft_vocab
        dict(
            run_id="E1F_IQ3_DAILY_OVL_VOCAB",
            title="UD-IQ3_XXS 128K Daily (resv 1024) | Pinned 12G + OVL + vocab",
            base_path=BASE_IQ3,
            quant_label="UD-IQ3_XXS",
            draft_label="Q2_0 MTP + CJK vocab",
            vram_resv=1024,
            res_budget=12.0,
            env_overrides={
                "STRATA_ADAPT_OVERLAP_RESIDENT": "1",
                "STRATA_RAM_KEEP_GIB": "4",
                "STRATA_RESIDENT_HEADROOM_GIB": "4",
            },
            use_draft_vocab=True,
            speed_only=True,
        ),
    ]

    all_summaries = []
    for r in runs:
        all_summaries.append(run_one(**r))

    out_sum = RAW_DIR / "exp1_summary.json"
    out_sum.write_text(json.dumps(all_summaries, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[DONE] Saved {out_sum}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
