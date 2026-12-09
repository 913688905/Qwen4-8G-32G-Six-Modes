#!/usr/bin/env python3
"""Stage 3 Rematch: Unlock Strata 0.1.75.1 Blackwell native ADAPT_FETCH=2 + ADAPT_OVERLAP=1
+ draft_vocab.bin, and run apples-to-apples Daily vs Extreme 128K head-to-head between
Unsloth UD-IQ4_XS (4-bit) and Unsloth UD-IQ3_XXS (3-bit)."""

from __future__ import annotations

import copy
import json
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STRATA_PY = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\python\python.exe")
HARNESS = Path(r"<BENCH_DATA_ROOT>\_bench_suite\strata_harness.py")
DRAFT_VOCAB = r"<USER_PROFILE>\AppData\Local\Strata\terminal\0.1.75.2\data\draft_vocab.bin"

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


def set_flag(argv: list[str], flag: str, val: str | None) -> list[str]:
    argv = strip_flag(argv, flag, has_val=(val is not None))
    if val is None:
        argv.append(flag)
    else:
        argv.extend([flag, val])
    return argv


def build_cfg(
    base_path: Path,
    vram_reserve_mib: int,
    resident_budget_gib: float,
    ram_keep_gib: int | None = None,
    use_native_adapt: bool = True,
    use_draft_vocab: bool = True,
) -> dict:
    cfg = copy.deepcopy(json.loads(base_path.read_text(encoding="utf-8-sig")))
    bstr = f"{resident_budget_gib:.1f}" if abs(resident_budget_gib * 10 - round(resident_budget_gib * 10)) < 1e-6 else f"{resident_budget_gib:.2f}"
    for key in ("args", "args_written", "user_args", "args_derived"):
        if key not in cfg or not isinstance(cfg[key], list):
            continue
        a = list(cfg[key])
        if use_native_adapt:
            a = strip_flag(a, "--adapt-async", has_val=True)
        a = set_flag(a, "--vram-reserve-mib", str(vram_reserve_mib))
        a = set_flag(a, "--resident-budget-gib", bstr)
        a = set_flag(a, "--kv-resident", "20480")
        a = set_flag(a, "--max-context", "131072")
        a = set_flag(a, "--pool-workers", "6")
        a = set_flag(a, "--suffix-draft", "3")
        if use_draft_vocab:
            a = set_flag(a, "--mtp-draft-vocab", DRAFT_VOCAB)
        cfg[key] = a

    if "launch_set" in cfg and isinstance(cfg["launch_set"], list):
        ls = [x for x in cfg["launch_set"] if not (use_native_adapt and x == "--adapt-async")]
        if use_draft_vocab and "--mtp-draft-vocab" not in ls:
            ls.append("--mtp-draft-vocab")
        cfg["launch_set"] = ls

    # Also keep user_defaults clean
    cfg["codex_compaction_cache"] = True
    cfg.pop("reasoning_budget_tokens", None)
    if "user_defaults" in cfg and isinstance(cfg["user_defaults"], dict):
        cfg["user_defaults"].pop("reasoning_budget_tokens", None)
        cfg["user_defaults"]["codex_compaction_cache"] = True

    env = dict(cfg.get("env") or {})
    env["STRATA_KV_GROW"] = "0"
    env["STRATA_ADAPT_OVERLAP"] = "1"
    env["STRATA_ADAPT_OVERLAP_RESIDENT"] = "1"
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
        "--engine-label", "Strata 0.1.75.1 (sm_120 native)",
        "--quant-label", quant_label,
        "--draft-label", draft_label,
        "--context-label", "128K",
        "--kv-label", kv_label,
        "--skip-pelican",
    ]
    if speed_only:
        cmd.append("--speed-only")

    print(f"\n{'='*72}\n[REMATCH] Launching {run_id}: {title}\n{'='*72}", flush=True)
    r = subprocess.run(cmd, check=False)
    print(f"[REMATCH] Finished {run_id} -> rc={r.returncode}", flush=True)
    return r.returncode


def main() -> int:
    phase = sys.argv[1] if len(sys.argv) > 1 else "all"
    rc1 = rc2 = rc3 = rc4 = 0
    used_budget = 12.5

    if phase in ("all", "iq4"):
        # 1) S3R1: UD-IQ4_XS @ 128K, standard safety (reserve 1024, budget 12.0), unlock ADAPT_FETCH=2 + draft_vocab
        c1 = build_cfg(BASE_IQ4_CFG, vram_reserve_mib=1024, resident_budget_gib=12.0, ram_keep_gib=2)
        rc1 = run_one(
            run_id="S3R1_IQ4_128K_native",
            out_dir=DIR_IQ4,
            cfg=c1,
            title="S3R1: UD-IQ4_XS 128K（解鎖 0.1.75.1 ADAPT_FETCH=2 + draft_vocab，標準安全預留）",
            quant_label="UD-IQ4_XS (4-bit)",
            draft_label="MTP Q2_0 + vocab + suffix3 + AF2",
            kv_label="int8 (res 20K, 12.0G, resv 1024)",
            speed_only=True,
        )

        # 2) S3R2: UD-IQ4_XS @ 128K EXTREME Pure Mode (reserve 640, try budget 12.5 -> fallback 12.0)
        rc2 = 1
        for b_try in (12.5, 12.0):
            used_budget = b_try
            c2 = build_cfg(BASE_IQ4_CFG, vram_reserve_mib=640, resident_budget_gib=b_try, ram_keep_gib=2)
            rc2 = run_one(
                run_id="S3R2_IQ4_128K_extreme",
                out_dir=DIR_IQ4,
                cfg=c2,
                title=f"S3R2: UD-IQ4_XS 128K 極限純淨專調（AF2 + vocab + resv 640 + budget {b_try}G）",
                quant_label="UD-IQ4_XS (4-bit)",
                draft_label="MTP Q2_0 + vocab + suffix3 + AF2",
                kv_label=f"int8 (res 20K, {b_try}G, resv 640)",
                speed_only=False,
            )
            if rc2 == 0:
                break
            print(f"[REMATCH] S3R2 failed with budget={b_try}G (rc={rc2}), falling back...", flush=True)

    if phase in ("all", "iq3"):
        # 3) S3R3: UD-IQ3_XXS @ 128K, standard daily safety (reserve 1024, budget 12.0), unlock ADAPT_FETCH=2 + draft_vocab
        c3 = build_cfg(BASE_IQ3_CFG, vram_reserve_mib=1024, resident_budget_gib=12.0, ram_keep_gib=None)
        rc3 = run_one(
            run_id="S3R3_IQ3_128K_native",
            out_dir=DIR_IQ3,
            cfg=c3,
            title="S3R3: UD-IQ3_XXS 128K（解鎖 0.1.75.1 ADAPT_FETCH=2 + draft_vocab，日常多工預留）",
            quant_label="UD-IQ3_XXS (3-bit)",
            draft_label="MTP Q2_0 + vocab + suffix3 + AF2",
            kv_label="int8 (res 20K, 12.0G, resv 1024)",
            speed_only=True,
        )

        # 4) S3R4: UD-IQ3_XXS @ 128K EXTREME Pure Mode (reserve 640, budget 12.0, FULL run w/ 16K Prefill + 100-pt Intel!)
        c4 = build_cfg(BASE_IQ3_CFG, vram_reserve_mib=640, resident_budget_gib=12.0, ram_keep_gib=None)
        rc4 = run_one(
            run_id="S3R4_IQ3_128K_extreme",
            out_dir=DIR_IQ3,
            cfg=c4,
            title="S3R4: UD-IQ3_XXS 128K 極限純淨專調（AF2 + vocab + resv 640 + budget 12.0G）",
            quant_label="UD-IQ3_XXS (3-bit)",
            draft_label="MTP Q2_0 + vocab + suffix3 + AF2",
            kv_label="int8 (res 20K, 12.0G, resv 640)",
            speed_only=False,
        )

    print(f"\n[REMATCH SUMMARY phase={phase}] S3R1={rc1} S3R2(b={used_budget})={rc2} S3R3={rc3} S3R4={rc4}", flush=True)
    return 0 if all(x == 0 for x in (rc1, rc2, rc3, rc4)) else 1


if __name__ == "__main__":
    raise SystemExit(main())
