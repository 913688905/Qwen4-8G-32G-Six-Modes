#!/usr/bin/env python3
"""Stage 4 Phase C (Grand Slam):
1) S4J_Basalt_128K_w10_mtp_opt: Combine w10 winner (from S4F) + S4G lossless tuning (mtp, resv 896, adapt 4/48/0.80, 128K elastic)
2) S4K_Basalt_128K_w10_dflash2_safe: Test if gentle adapt-every 8 + swaps 32 + resv 1152 + w10 + relaxed 0.15 makes DFlash 2 0-timeout at 100-125+ tok/s!
3) S4L_Basalt_128K_w10_mtp_turbo: Combine w10 + S4H Mode 3 turbo (mtp, resv 896, adapt 4/48/0.80, relaxed 0.15, route-prior 1.0)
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


def make_cfg(*, drafter: str, vram_reserve_mib: int, pool_workers: int, adapt_every: int, adapt_swaps: int,
             adapt_decay: float = 0.80, extra_engine: dict | None = None) -> dict:
    engine: dict = {
        "kv": "int8",
        "max-context": 131072,
        "ple-io": "direct",
        "drafter": drafter,
        "spec": 8,
        "suffix-draft": 3,
        "vram-reserve-mib": vram_reserve_mib,
        "pool-workers": pool_workers,
        "checkpoint-pool-mib": 512,
        "ram-reserve-mib": 1024,
        "resident-experts": True,
        "adapt-every": adapt_every,
        "adapt-swaps": adapt_swaps,
        "adapt-decay": adapt_decay,
    }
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


def run_one(run_id: str, cfg: dict, title: str, draft_label: str) -> int:
    raw_dir = OUT_DIR / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)
    cfg_path = raw_dir / f"{run_id}_input_config.json"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    cmd = [
        str(STRATA_PY), str(HARNESS),
        "--config", str(cfg_path),
        "--out-dir", str(OUT_DIR),
        "--run-id", run_id,
        "--title", title,
        "--engine-label", "Basalt 0.7.1",
        "--quant-label", "NVFP4 (34.38 GB)",
        "--draft-label", draft_label,
        "--context-label", "128K",
        "--kv-label", "int8 (elastic VRAM)",
        "--skip-pelican",
    ]
    print(f"\n{'='*72}\n[STAGE4-C] Launching {run_id}: {title}\n{'='*72}", flush=True)
    r = subprocess.run(cmd, check=False)
    print(f"[STAGE4-C] Finished {run_id} -> rc={r.returncode}", flush=True)
    return r.returncode


def main() -> int:
    rc1 = run_one(
        "S4J_Basalt_128K_w10_mtp_opt",
        make_cfg(drafter="mtp", vram_reserve_mib=896, pool_workers=10, adapt_every=4, adapt_swaps=48),
        "S4J: Basalt 128K 無損封頂（MTP + w10 + resv 896 + adapt 4/48/0.80 滿測）",
        "MTP Q2_0 (spec 8 + w10 + suffix3)",
    )
    rc2 = run_one(
        "S4L_Basalt_128K_w10_mtp_turbo",
        make_cfg(drafter="mtp", vram_reserve_mib=896, pool_workers=10, adapt_every=4, adapt_swaps=48,
                 extra_engine={"relaxed-drafting": 0.15, "route-prior": 1.0}),
        "S4L: Basalt 128K 極限模式3封頂（MTP + w10 + relaxed 0.15 + route-prior 1.0 滿測）",
        "MTP Q2_0 + w10 + relaxed 0.15 + prior 1.0",
    )
    rc3 = run_one(
        "S4K_Basalt_128K_w10_dflash2_safe",
        make_cfg(drafter="dflash2", vram_reserve_mib=1152, pool_workers=10, adapt_every=8, adapt_swaps=32,
                 extra_engine={"relaxed-drafting": 0.15}),
        "S4K: Basalt 128K DFlash 2 緩換入探索（DFlash2 + w10 + resv 1152 + adapt 8/32 + relaxed 0.15）",
        "DFlash 2 (spec 8 + w10 + adapt 8/32)",
    )
    print(f"\n[STAGE4-C SUMMARY] S4J={rc1} S4L={rc2} S4K={rc3}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
