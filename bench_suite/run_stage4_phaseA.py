#!/usr/bin/env python3
"""Stage 4 Phase A: Basalt v0.7.1 + Qwen4-35B-A3B-NVFP4 (34.38 GB) baseline suite:
1) S4A_Basalt_64K_dflash2: 64K int8, DFlash 2 (spec 8), resv 1152, w6, ckpt 512 (FULL 100-pt Intel + 16K Prefill)
2) S4B_Basalt_64K_mtp:     64K int8, MTP (spec 8),      resv 1152, w6, ckpt 512 (FULL 100-pt Intel + 16K Prefill)
3) S4C_Basalt_128K_dflash2: 128K int8 (kv-resident 20480), DFlash 2, resv 1152, w6, ckpt 512 (FULL 100-pt Intel + 16K Prefill)
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

STRATA_PY = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current\python\python.exe")
HARNESS = Path(r"<BENCH_DATA_ROOT>\_bench_suite\basalt_harness.py")
MODEL_PATH = r"<MODELS_ROOT>\basalt\models\Qwen4-35B-A3B-NVFP4.basalt"
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05_Phase5_Basalt071_NVFP4")


def make_cfg(
    *,
    max_context: int = 65536,
    kv: str = "int8",
    kv_resident: int | None = None,
    drafter: str = "dflash2",
    spec: int = 8,
    vram_reserve_mib: int = 1152,
    pool_workers: int = 6,
    checkpoint_pool_mib: int = 512,
    ram_reserve_mib: int = 2048,
    adapt_every: int | None = None,
    adapt_swaps: int | None = None,
    adapt_decay: float | None = None,
    resident_budget_gib: float | None = None,
    extra_engine: dict | None = None,
) -> dict:
    engine: dict = {
        "kv": kv,
        "max-context": max_context,
        "ple-io": "direct",
        "drafter": drafter,
        "spec": spec,
        "suffix-draft": 3,
        "vram-reserve-mib": vram_reserve_mib,
        "pool-workers": pool_workers,
        "checkpoint-pool-mib": checkpoint_pool_mib,
        "ram-reserve-mib": ram_reserve_mib,
        "resident-experts": True,
    }
    if kv_resident is not None:
        engine["kv-resident"] = kv_resident
    if adapt_every is not None:
        engine["adapt-every"] = adapt_every
    if adapt_swaps is not None:
        engine["adapt-swaps"] = adapt_swaps
    if adapt_decay is not None:
        engine["adapt-decay"] = adapt_decay
    if resident_budget_gib is not None:
        engine["resident-budget-gib"] = resident_budget_gib
    if extra_engine:
        engine.update(extra_engine)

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


def run_one(run_id: str, cfg: dict, title: str, draft_label: str, ctx_label: str, kv_label: str, speed_only: bool = False) -> int:
    raw_dir = OUT_DIR / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = raw_dir / f"{run_id}_input_config.json"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    cmd = [
        str(STRATA_PY),
        str(HARNESS),
        "--config", str(cfg_path),
        "--out-dir", str(OUT_DIR),
        "--run-id", run_id,
        "--title", title,
        "--engine-label", "Basalt 0.7.1",
        "--quant-label", "NVFP4 (34.38 GB)",
        "--draft-label", draft_label,
        "--context-label", ctx_label,
        "--kv-label", kv_label,
        "--skip-pelican",
    ]
    if speed_only:
        cmd.append("--speed-only")

    print(f"\n{'='*72}\n[STAGE4-A] Launching {run_id}: {title}\n{'='*72}", flush=True)
    r = subprocess.run(cmd, check=False)
    print(f"[STAGE4-A] Finished {run_id} -> rc={r.returncode}", flush=True)
    return r.returncode


def main() -> int:
    only = sys.argv[1] if len(sys.argv) > 1 else "all"
    rcs = {}

    if only in ("all", "S4A"):
        c = make_cfg(max_context=65536, kv="int8", drafter="dflash2", spec=8, vram_reserve_mib=1152, pool_workers=6)
        rcs["S4A"] = run_one(
            "S4A_Basalt_64K_dflash2", c,
            "S4A: Basalt 0.7.1 NVFP4 64K（DFlash 2｜resv 1152｜w6｜ckpt 512M 滿測）",
            "DFlash 2 (spec 8 + suffix3)", "64K", "int8 (elastic VRAM)", speed_only=False
        )

    if only in ("all", "S4B"):
        c = make_cfg(max_context=65536, kv="int8", drafter="mtp", spec=8, vram_reserve_mib=1152, pool_workers=6)
        rcs["S4B"] = run_one(
            "S4B_Basalt_64K_mtp", c,
            "S4B: Basalt 0.7.1 NVFP4 64K（內建 MTP｜resv 1152｜w6｜ckpt 512M 滿測）",
            "MTP Q2_0 (spec 8 + suffix3)", "64K", "int8 (elastic VRAM)", speed_only=False
        )

    if only in ("all", "S4C"):
        c = make_cfg(max_context=131072, kv="int8", kv_resident=20480, drafter="dflash2", spec=8, vram_reserve_mib=1152, pool_workers=6)
        rcs["S4C"] = run_one(
            "S4C_Basalt_128K_dflash2", c,
            "S4C: Basalt 0.7.1 NVFP4 128K（DFlash 2｜kv-resident 20K｜resv 1152｜w6 滿測）",
            "DFlash 2 (spec 8 + suffix3)", "128K", "int8 (res 20K, stream)", speed_only=False
        )

    print(f"\n[STAGE4-A SUMMARY] {rcs}", flush=True)
    return 0 if all(v == 0 for v in rcs.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
