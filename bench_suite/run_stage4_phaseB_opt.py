#!/usr/bin/env python3
"""Stage 4 Phase B: Autonomous Basalt v0.7.1 NVFP4 Optimization Suite on RTX 5060 8GB + i7-13700HX + 32GB RAM."""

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
    max_context: int = 131072,
    kv: str = "int8",
    kv_resident: int | None = None,
    drafter: str = "mtp",
    spec: int = 8,
    vram_reserve_mib: int = 1024,
    pool_workers: int = 6,
    checkpoint_pool_mib: int = 512,
    ram_reserve_mib: int = 1024,
    adapt_every: int | None = None,
    adapt_swaps: int | None = 32,
    adapt_decay: float | None = None,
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

    print(f"\n{'='*72}\n[STAGE4-B] Launching {run_id}: {title}\n{'='*72}", flush=True)
    r = subprocess.run(cmd, check=False)
    print(f"[STAGE4-B] Finished {run_id} -> rc={r.returncode}", flush=True)
    return r.returncode


def read_metrics(run_id: str) -> dict:
    p = OUT_DIR / "raw" / f"{run_id}_bench_results.json"
    if not p.exists():
        return {"code": 0.0, "prose": 0.0, "intel": 0, "ok": False}
    d = json.loads(p.read_text(encoding="utf-8"))
    tests = d.get("tests", {})
    sc = tests.get("speed_code", {})
    sp = tests.get("speed_prose", {})
    code = float(sc.get("engine_log", {}).get("engine_decode_tps") or sc.get("wall_decode_tps") or 0.0)
    prose = float(sp.get("engine_log", {}).get("engine_decode_tps") or sp.get("wall_decode_tps") or 0.0)
    intel = int(d.get("summary", {}).get("intel_total_score") or 0)
    # Check if any test errored in engine log
    lp = OUT_DIR / "raw" / f"{run_id}_engine.log"
    err = ("unrecoverable verification failure" in lp.read_text(encoding="utf-8", errors="replace")) if lp.exists() else True
    return {"code": code, "prose": prose, "intel": intel, "ok": (not err)}


def main() -> int:
    # 1) S4D: 128K Elastic KV + MTP (fixes S4C's adaptive-swap starvation & zero timeout!)
    c_s4d = make_cfg(max_context=131072, kv="int8", kv_resident=None, drafter="mtp", spec=8,
                     vram_reserve_mib=1024, pool_workers=6, adapt_swaps=32, ram_reserve_mib=1024)
    run_one("S4D_Basalt_128K_mtp_elastic", c_s4d,
            "S4D: Basalt 128K 優化（Elastic KV + MTP + resv 1024 + swaps 32 + w6 滿測）",
            "MTP Q2_0 (spec 8 + suffix3)", "128K", "int8 (elastic VRAM)", speed_only=False)
    m_s4d = read_metrics("S4D_Basalt_128K_mtp_elastic")
    print(f"[STAGE4-B] S4D metrics: {m_s4d}", flush=True)

    # 2) S4E: 128K Elastic KV + DFlash 2 (test if resv 1280 + adapt-every 2 + swaps 32 cures DFlash 2 WDDM timeout!)
    c_s4e = make_cfg(max_context=131072, kv="int8", kv_resident=None, drafter="dflash2", spec=8,
                     vram_reserve_mib=1280, pool_workers=6, adapt_every=2, adapt_swaps=32, ram_reserve_mib=1024)
    run_one("S4E_Basalt_128K_dflash2_tuned", c_s4e,
            "S4E: Basalt 128K 穩定優化（Elastic KV + DFlash 2 + resv 1280 + every 2 / swaps 32 滿測）",
            "DFlash 2 (spec 8 + suffix3)", "128K", "int8 (elastic VRAM)", speed_only=False)
    m_s4e = read_metrics("S4E_Basalt_128K_dflash2_tuned")
    print(f"[STAGE4-B] S4E metrics: {m_s4e}", flush=True)

    # 3) S4F: Worker count sweep (w6 already measured in S4D -> test w7, w8, w10 on 128K MTP Elastic!)
    worker_scores = {6: (m_s4d["code"] + m_s4d["prose"]) / 2.0}
    for w in (7, 8, 10):
        rid = f"S4F_Basalt_128K_w{w}"
        cw = make_cfg(max_context=131072, kv="int8", kv_resident=None, drafter="mtp", spec=8,
                      vram_reserve_mib=1024, pool_workers=w, adapt_swaps=32, ram_reserve_mib=1024)
        run_one(rid, cw, f"S4F: Basalt 128K CPU 執行緒掃描（pool-workers {w}）",
                "MTP Q2_0 (spec 8)", "128K", "int8 (elastic VRAM)", speed_only=True)
        mw = read_metrics(rid)
        worker_scores[w] = (mw["code"] + mw["prose"]) / 2.0 if mw["ok"] else 0.0
        print(f"[STAGE4-B] w={w} -> {mw} (avg={worker_scores[w]:.1f})", flush=True)

    best_w = max(worker_scores, key=lambda k: worker_scores[k])
    # Pick best crash-free drafter (require 0 timeouts + intel 100)
    use_dflash2 = (m_s4e["ok"] and m_s4e["intel"] == 100 and m_s4e["code"] > m_s4d["code"] + 2.0)
    best_drafter = "dflash2" if use_dflash2 else "mtp"
    best_resv = 1152 if best_drafter == "dflash2" else 896
    print(f"\n[STAGE4-B] AUTO-SELECT -> best_w={best_w} ({worker_scores}), best_drafter={best_drafter}, resv={best_resv}", flush=True)

    # 4) S4G: Lossless 128K Extreme Optimization (best_w + best_drafter + tuned reserve & adapt cadence, FULL 100-pt Intel!)
    c_s4g = make_cfg(max_context=131072, kv="int8", kv_resident=None, drafter=best_drafter, spec=8,
                     vram_reserve_mib=best_resv, pool_workers=best_w, adapt_every=4, adapt_swaps=48, adapt_decay=0.80,
                     ram_reserve_mib=1024)
    run_one("S4G_Basalt_128K_opt_lossless", c_s4g,
            f"S4G: Basalt 128K 無損最優定案（{best_drafter} + w{best_w} + resv {best_resv} + adapt 4/48/0.80 滿測）",
            f"{best_drafter.upper()} (spec 8 + suffix3)", "128K", "int8 (elastic VRAM)", speed_only=False)

    # 5) S4H: Mode 3 Extreme Turbo (relaxed-drafting 0.15 + route-prior 1.0, FULL 100-pt Intel to verify 0 tool JSON loss!)
    c_s4h = make_cfg(max_context=131072, kv="int8", kv_resident=None, drafter=best_drafter, spec=8,
                     vram_reserve_mib=best_resv, pool_workers=best_w, adapt_every=4, adapt_swaps=48, adapt_decay=0.80,
                     ram_reserve_mib=1024,
                     extra_engine={"relaxed-drafting": 0.15, "route-prior": 1.0})
    run_one("S4H_Basalt_128K_mode3_turbo", c_s4h,
            f"S4H: Basalt 128K 極限模式3探索（{best_drafter} + w{best_w} + relaxed-draft 0.15 + route-prior 1.0 滿測）",
            f"{best_drafter.upper()} + relaxed 0.15 + prior 1.0", "128K", "int8 (elastic VRAM)", speed_only=False)

    # 6) S4I: 256K Long-Context Feasibility Probe (kv-resident 20480 + adapt-swaps 32 + ram-reserve 1024 + best_w + mtp)
    c_s4i = make_cfg(max_context=262144, kv="int8", kv_resident=20480, drafter="mtp", spec=8,
                     vram_reserve_mib=1024, pool_workers=best_w, adapt_swaps=32, ram_reserve_mib=1024)
    run_one("S4I_Basalt_256K_probe", c_s4i,
            f"S4I: Basalt 256K 長上下文可行性探測（MTP + kv-resident 20K + swaps 32 + w{best_w}）",
            "MTP Q2_0 (spec 8)", "256K", "int8 (res 20K, stream)", speed_only=True)

    print("\n[STAGE4-B ALL DONE]", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
