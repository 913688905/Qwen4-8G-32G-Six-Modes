#!/usr/bin/env python3
"""Stage 3 V2 Re-test after reclaiming +526 MiB VRAM (idle VRAM dropped 943 -> 417 MiB):
1) S3V2_IQ4_128K_640: UD-IQ4_XS @ 128K, resv 640, budget 12.5G, async, w6 (FULL w/ 16K Prefill + 100-pt Intel)
2) S3V2_IQ4_128K_448: UD-IQ4_XS @ 128K, resv 448, try budget 12.8G -> 12.5G, async, w6 (speed-only)
3) S3V2_IQ3_128K_daily: UD-IQ3_XXS @ 128K, resv 1024, budget 12.0G, async, w6 (speed-only)
4) S3V2_IQ3_128K_640: UD-IQ3_XXS @ 128K, resv 640, budget 12.0G, async, w6 (FULL w/ 16K Prefill + 100-pt Intel)
"""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STRATA_PY = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\python\python.exe")
HARNESS = Path(r"<BENCH_DATA_ROOT>\_bench_suite\strata_harness.py")

BASE_IQ4_CFG = Path(r"<BENCH_DATA_ROOT>\03_Phase3_UD-IQ4_XS黃金4bit\raw\S2C_IQ4XS_128K_cached_launch_config.json")
BASE_IQ3_CFG = Path(r"<BENCH_DATA_ROOT>\04_Phase4_ISTA_GSQ-RCO_IQ3\raw\S1_UD_IQ3_128K_ref_launch_config.json")

DIR_IQ4 = Path(r"<BENCH_DATA_ROOT>\03_Phase3_UD-IQ4_XS黃金4bit")
DIR_IQ3 = Path(r"<BENCH_DATA_ROOT>\04_Phase4_ISTA_GSQ-RCO_IQ3")


def strip_flag(argv: list[str], flag: str, has_val: bool = True) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(argv):
        if argv[i] == flag:
            i += 2 if has_val else 1
            continue
        out.append(argv[i])
        i += 1
    return out


def set_flag(argv: list[str], flag: str, val: str) -> list[str]:
    argv = strip_flag(argv, flag, has_val=True)
    argv.extend([flag, val])
    return argv


def build_cfg(base_path: Path, vram_reserve_mib: int, resident_budget_gib: float, ram_keep_gib: int | None) -> dict:
    cfg = copy.deepcopy(json.loads(base_path.read_text(encoding="utf-8-sig")))
    bstr = f"{resident_budget_gib:.1f}"
    for key in ("args", "args_written", "user_args", "args_derived"):
        if key not in cfg or not isinstance(cfg[key], list):
            continue
        a = list(cfg[key])
        a = set_flag(a, "--adapt-async", "1")
        a = set_flag(a, "--vram-reserve-mib", str(vram_reserve_mib))
        a = set_flag(a, "--resident-budget-gib", bstr)
        a = set_flag(a, "--kv-resident", "20480")
        a = set_flag(a, "--max-context", "131072")
        a = set_flag(a, "--pool-workers", "6")
        a = set_flag(a, "--suffix-draft", "3")
        cfg[key] = a

    if "launch_set" in cfg and isinstance(cfg["launch_set"], list):
        ls = list(cfg["launch_set"])
        if "--adapt-async" not in ls:
            ls.append("--adapt-async")
        cfg["launch_set"] = ls

    cfg["codex_compaction_cache"] = True
    cfg.pop("reasoning_budget_tokens", None)
    if "user_defaults" in cfg and isinstance(cfg["user_defaults"], dict):
        cfg["user_defaults"].pop("reasoning_budget_tokens", None)
        cfg["user_defaults"]["codex_compaction_cache"] = True

    env = dict(cfg.get("env") or {})
    env["STRATA_KV_GROW"] = "0"
    env.pop("STRATA_ADAPT_OVERLAP", None)
    env.pop("STRATA_ADAPT_OVERLAP_RESIDENT", None)
    env.pop("STRATA_ADAPT_FETCH", None)
    if ram_keep_gib is not None:
        env["STRATA_RAM_KEEP_GIB"] = str(ram_keep_gib)
        env["STRATA_RESIDENT_HEADROOM_GIB"] = str(ram_keep_gib)
    else:
        env["STRATA_RAM_KEEP_GIB"] = "4"
        env["STRATA_RESIDENT_HEADROOM_GIB"] = "4"
    cfg["env"] = env
    return cfg


def run_one(run_id: str, out_dir: Path, cfg: dict, title: str, quant_label: str, kv_label: str, speed_only: bool) -> int:
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = raw_dir / f"{run_id}_input_config.json"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    cmd = [
        str(STRATA_PY),
        str(HARNESS),
        "--config", str(cfg_path),
        "--out-dir", str(out_dir),
        "--run-id", run_id,
        "--title", title,
        "--engine-label", "Strata 0.1.75.1 (空載417MiB)",
        "--quant-label", quant_label,
        "--draft-label", "MTP Q2_0 + suffix3 + w6 + async",
        "--context-label", "128K",
        "--kv-label", kv_label,
        "--skip-pelican",
    ]
    if speed_only:
        cmd.append("--speed-only")

    print(f"\n{'='*72}\n[S3V2] Launching {run_id}: {title}\n{'='*72}", flush=True)
    r = subprocess.run(cmd, check=False)
    print(f"[S3V2] Finished {run_id} -> rc={r.returncode}", flush=True)
    return r.returncode


def main() -> int:
    # 1) UD-IQ4_XS @ 128K resv 640, budget 12.5G (FULL)
    c1 = build_cfg(BASE_IQ4_CFG, vram_reserve_mib=640, resident_budget_gib=12.5, ram_keep_gib=2)
    rc1 = run_one(
        "S3V2_IQ4_128K_640", DIR_IQ4, c1,
        "S3V2: UD-IQ4_XS 128K（清顯存+526M後｜resv 640 / 12.5G / async 滿測）",
        "UD-IQ4_XS (4-bit)", "int8 (res 20K, 12.5G, resv 640)", speed_only=False
    )

    # 2) UD-IQ4_XS @ 128K ultra-tight resv 448, try budget 12.8 -> 12.5 (speed-only)
    rc2 = 1
    used_b = 12.8
    for b_try in (12.8, 12.5):
        used_b = b_try
        c2 = build_cfg(BASE_IQ4_CFG, vram_reserve_mib=448, resident_budget_gib=b_try, ram_keep_gib=2)
        rc2 = run_one(
            "S3V2_IQ4_128K_448", DIR_IQ4, c2,
            f"S3V2: UD-IQ4_XS 128K 鋼絲極限（清顯存後｜resv 448 / {b_try}G / async）",
            "UD-IQ4_XS (4-bit)", f"int8 (res 20K, {b_try}G, resv 448)", speed_only=True
        )
        if rc2 == 0:
            break
        print(f"[S3V2] IQ4 resv 448 failed at budget={b_try}G (rc={rc2}), falling back...", flush=True)

    # 3) UD-IQ3_XXS @ 128K daily resv 1024, budget 12.0G (speed-only)
    c3 = build_cfg(BASE_IQ3_CFG, vram_reserve_mib=1024, resident_budget_gib=12.0, ram_keep_gib=None)
    rc3 = run_one(
        "S3V2_IQ3_128K_daily", DIR_IQ3, c3,
        "S3V2: UD-IQ3_XXS 128K 日常（清顯存+526M後｜resv 1024 / 12.0G / async）",
        "UD-IQ3_XXS (3-bit)", "int8 (res 20K, 12.0G, resv 1024)", speed_only=True
    )

    # 4) UD-IQ3_XXS @ 128K extreme resv 640, budget 12.0G (FULL)
    c4 = build_cfg(BASE_IQ3_CFG, vram_reserve_mib=640, resident_budget_gib=12.0, ram_keep_gib=None)
    rc4 = run_one(
        "S3V2_IQ3_128K_640", DIR_IQ3, c4,
        "S3V2: UD-IQ3_XXS 128K 極限（清顯存+526M後｜resv 640 / 12.0G / async 滿測）",
        "UD-IQ3_XXS (3-bit)", "int8 (res 20K, 12.0G, resv 640)", speed_only=False
    )

    print(f"\n[S3V2 SUMMARY] IQ4_640={rc1} IQ4_448(b={used_b})={rc2} IQ3_daily={rc3} IQ3_640={rc4}", flush=True)
    return 0 if all(x == 0 for x in (rc1, rc2, rc3, rc4)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
