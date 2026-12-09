#!/usr/bin/env python3
"""Stage 3 Rematch Part 2:
Cleanly test TRUE STRATA_ADAPT_FETCH=2 (removing both --adapt-async AND STRATA_ADAPT_OVERLAP)
vs --adapt-async 1 on UD-IQ4_XS 128K Extreme (resv 640, budget 12.5G),
then run UD-IQ3_XXS 128K Daily (AF2) and Extreme (resv 640, budget 12.0G, FULL w/ 16K Prefill + Intel)."""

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


def build_cfg(
    base_path: Path,
    vram_reserve_mib: int,
    resident_budget_gib: float,
    adapt_mode: str,  # "af2" or "async"
    ram_keep_gib: int | None = None,
) -> dict:
    cfg = copy.deepcopy(json.loads(base_path.read_text(encoding="utf-8-sig")))
    bstr = f"{resident_budget_gib:.1f}"
    for key in ("args", "args_written", "user_args", "args_derived"):
        if key not in cfg or not isinstance(cfg[key], list):
            continue
        a = list(cfg[key])
        if adapt_mode == "af2":
            a = strip_flag(a, "--adapt-async", has_val=True)
        elif adapt_mode == "async":
            a = set_flag(a, "--adapt-async", "1")
        else:
            raise ValueError(adapt_mode)
        a = set_flag(a, "--vram-reserve-mib", str(vram_reserve_mib))
        a = set_flag(a, "--resident-budget-gib", bstr)
        a = set_flag(a, "--kv-resident", "20480")
        a = set_flag(a, "--max-context", "131072")
        a = set_flag(a, "--pool-workers", "6")
        a = set_flag(a, "--suffix-draft", "3")
        cfg[key] = a

    if "launch_set" in cfg and isinstance(cfg["launch_set"], list):
        ls = [x for x in cfg["launch_set"] if x != "--adapt-async"]
        if adapt_mode == "async":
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
    if adapt_mode == "af2":
        env["STRATA_ADAPT_FETCH"] = "2"
    if ram_keep_gib is not None:
        env["STRATA_RAM_KEEP_GIB"] = str(ram_keep_gib)
        env["STRATA_RESIDENT_HEADROOM_GIB"] = str(ram_keep_gib)
    else:
        env["STRATA_RAM_KEEP_GIB"] = "4"
        env["STRATA_RESIDENT_HEADROOM_GIB"] = "4"
    cfg["env"] = env
    return cfg


def run_one(
    run_id: str,
    out_dir: Path,
    cfg: dict,
    title: str,
    quant_label: str,
    draft_label: str,
    kv_label: str,
    speed_only: bool,
) -> int:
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
        "--engine-label", "Strata 0.1.75.1",
        "--quant-label", quant_label,
        "--draft-label", draft_label,
        "--context-label", "128K",
        "--kv-label", kv_label,
        "--skip-pelican",
    ]
    if speed_only:
        cmd.append("--speed-only")

    print(f"\n{'='*72}\n[REMATCH2] Launching {run_id}: {title}\n{'='*72}", flush=True)
    r = subprocess.run(cmd, check=False)
    print(f"[REMATCH2] Finished {run_id} -> rc={r.returncode}", flush=True)
    return r.returncode


def read_code_tps(out_dir: Path, run_id: str) -> float:
    p = out_dir / "raw" / f"{run_id}_bench_results.json"
    if not p.exists():
        return 0.0
    d = json.loads(p.read_text(encoding="utf-8"))
    t = d.get("tests", {}).get("speed_code", {})
    e = t.get("engine_log", {})
    return float(e.get("engine_decode_tps") or d.get("summary", {}).get("code_decode_tps") or 0.0)


def main() -> int:
    # 1) UD-IQ4_XS @ 128K Extreme + TRUE ADAPT_FETCH=2
    c_iq4_af2 = build_cfg(BASE_IQ4_CFG, vram_reserve_mib=640, resident_budget_gib=12.5, adapt_mode="af2", ram_keep_gib=2)
    rc1 = run_one(
        run_id="S3R2B_IQ4_128K_AF2",
        out_dir=DIR_IQ4,
        cfg=c_iq4_af2,
        title="S3R2B: UD-IQ4_XS 128K 極限（真 ADAPT_FETCH=2 + resv 640 + budget 12.5G）",
        quant_label="UD-IQ4_XS (4-bit)",
        draft_label="MTP Q2_0 + suffix3 + AF2",
        kv_label="int8 (res 20K, 12.5G, resv 640)",
        speed_only=True,
    )

    # 2) UD-IQ4_XS @ 128K Extreme + --adapt-async 1
    c_iq4_async = build_cfg(BASE_IQ4_CFG, vram_reserve_mib=640, resident_budget_gib=12.5, adapt_mode="async", ram_keep_gib=2)
    rc2 = run_one(
        run_id="S3R2C_IQ4_128K_async",
        out_dir=DIR_IQ4,
        cfg=c_iq4_async,
        title="S3R2C: UD-IQ4_XS 128K 極限（--adapt-async 1 + resv 640 + budget 12.5G）",
        quant_label="UD-IQ4_XS (4-bit)",
        draft_label="MTP Q2_0 + suffix3 + async",
        kv_label="int8 (res 20K, 12.5G, resv 640)",
        speed_only=True,
    )

    # 3) UD-IQ3_XXS @ 128K Daily (resv 1024, budget 12.0G) + TRUE ADAPT_FETCH=2 (compare directly to S1_128K async=73.6!)
    c_iq3_af2 = build_cfg(BASE_IQ3_CFG, vram_reserve_mib=1024, resident_budget_gib=12.0, adapt_mode="af2", ram_keep_gib=None)
    rc3 = run_one(
        run_id="S3R3_IQ3_128K_AF2_daily",
        out_dir=DIR_IQ3,
        cfg=c_iq3_af2,
        title="S3R3: UD-IQ3_XXS 128K 日常（真 ADAPT_FETCH=2 + resv 1024 + budget 12.0G）",
        quant_label="UD-IQ3_XXS (3-bit)",
        draft_label="MTP Q2_0 + suffix3 + AF2",
        kv_label="int8 (res 20K, 12.0G, resv 1024)",
        speed_only=True,
    )

    iq3_af2_tps = read_code_tps(DIR_IQ3, "S3R3_IQ3_128K_AF2_daily")
    best_iq3_mode = "af2" if iq3_af2_tps > 73.6 else "async"
    print(f"\n[REMATCH2] IQ3 Daily AF2={iq3_af2_tps} vs Async(S1_128K)=73.6 -> picking '{best_iq3_mode}' for S3R4 Extreme FULL!", flush=True)

    # 4) UD-IQ3_XXS @ 128K Extreme (resv 640, budget 12.0G, FULL w/ 16K Prefill + 100-pt Intel!)
    c_iq3_ext = build_cfg(BASE_IQ3_CFG, vram_reserve_mib=640, resident_budget_gib=12.0, adapt_mode=best_iq3_mode, ram_keep_gib=None)
    rc4 = run_one(
        run_id="S3R4_IQ3_128K_extreme",
        out_dir=DIR_IQ3,
        cfg=c_iq3_ext,
        title=f"S3R4: UD-IQ3_XXS 128K 極限（{best_iq3_mode} + resv 640 + budget 12.0G，完整實測）",
        quant_label="UD-IQ3_XXS (3-bit)",
        draft_label=f"MTP Q2_0 + suffix3 + {best_iq3_mode}",
        kv_label="int8 (res 20K, 12.0G, resv 640)",
        speed_only=False,
    )

    print(f"\n[REMATCH2 SUMMARY] S3R2B={rc1} S3R2C={rc2} S3R3={rc3}(tps={iq3_af2_tps}) S3R4({best_iq3_mode})={rc4}", flush=True)
    return 0 if all(x == 0 for x in (rc1, rc2, rc3, rc4)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
