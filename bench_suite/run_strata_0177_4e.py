#!/usr/bin/env python3
"""Stage 4e (v3 - Final 6-Config Lightning Speed Screen): Strata 0.1.77 (0.2.29).

All runs strictly 128K (--max-context 131072, --kv int8, --kv-resident 20480), w6 (zero HT contention),
--speed-only (~70s/run). Tests:
  - S77_A_IQ4_1207MTP_Overlap : UD-IQ4_XS + 1207 Q2 MTP + STRATA_ADAPT_OVERLAP_RESIDENT=1 (resv 448)
  - S77_B_IQ4_DFlash2_Async   : UD-IQ4_XS + DFlash2 (spec 6, conf 0.50) + --adapt-async 1 (resv 448)
  - S77_C_GSQ_1207Q2MTP_Daily : GSQ-RCO-IQ3_XXS + 1207 Q2 MTP + --adapt-async 1 + Pinned 11.5G (resv 896)
  - S77_D_GSQ_1207Q2MTP_Max   : GSQ-RCO-IQ3_XXS + 1207 Q2 MTP + --adapt-async 1 + Pinned 11.5G (resv 448)
  - S77_E_GSQ_DFlash2_Max     : GSQ-RCO-IQ3_XXS + DFlash2 (spec 6, conf 0.50) + --adapt-async 1 + Pinned 11.5G (resv 448)
  - S77_F_IQ3_1207Q2MTP_Daily : UD-IQ3_XXS + 1207 Q2 MTP + --adapt-async 1 + Pinned 12.0G (resv 896)
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

CTRL_0177 = r"<STRATA_CONTROL_DIR>"
STRATA_PY = CTRL_0177 + r"\python\python.exe"
ENG_0177_DIR = r"<USER_PROFILE>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda-cuda13"
ENG_0177_EXE = ENG_0177_DIR + r"\strata.exe"
HARNESS = r"<BENCH_DATA_ROOT>\_bench_suite\strata_harness.py"

MTP_1207_Q2 = r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b\mtp-rt-q2-vocab-1207"
DF2_PACK = r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b\qwen4-35b-a3b-dflash2.q4_0-selq4.pack"

BASE_IQ4 = Path(r"<BENCH_DATA_ROOT>\03_Phase3_UD-IQ4_XS黃金4bit\raw\S3V2_IQ4_128K_448_launch_config.json")
BASE_IQ3 = Path(r"<BENCH_DATA_ROOT>\04_Phase4_ISTA_GSQ-RCO_IQ3\raw\S3V2_IQ3_128K_640_launch_config.json")

GSQ_PACK = r"<MODELS_ROOT>\strata\packs\qwen4-35b-a3b-gsq-rco-iq3_xxs"
GSQ_TRUNK = r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b-gsq-iq3\trunk40-GSQ-RCO-IQ3_XXS.gguf"
GSQ_TOKENIZER = GSQ_PACK + r"\tokenizer"

OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ")
RAW_DIR = OUT_DIR / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)


def set_arg(arg_list: list[str], flag: str, val: str | None) -> list[str]:
    out = []
    i = 0
    found = False
    while i < len(arg_list):
        if arg_list[i] == flag:
            found = True
            has_val = (i + 1 < len(arg_list) and not str(arg_list[i + 1]).startswith("--"))
            if val == "__BARE__":
                out.append(flag)
            elif val is not None:
                out.extend([flag, val])
            i += 2 if has_val else 1
        else:
            out.append(arg_list[i])
            i += 1
    if not found and val is not None:
        if val == "__BARE__":
            out.append(flag)
        else:
            out.extend([flag, val])
    return out


def make_cfg(
    base_path: Path,
    run_id: str,
    *,
    model_kind: str,
    vram_resv: int,
    res_budget: float,
    pool_workers: int,
    adapt_async: bool,
    env_overrides: dict[str, str],
    drafter: str,
    spec: int = 4,
    draft_conf: float | None = None,
) -> Path:
    cfg = json.loads(base_path.read_text(encoding="utf-8-sig"))
    cfg["exe"] = ENG_0177_EXE
    cfg["lib_dirs"] = [ENG_0177_DIR]
    cfg["cwd"] = CTRL_0177
    cfg["backend"] = "cuda"

    if model_kind == "gsq":
        cfg["model_name"] = "qwen4-35b-a3b-gsq-rco-iq3_xxs"
        cfg["tokenizer"] = GSQ_TOKENIZER

    for key in ("args", "args_written", "args_derived", "user_args"):
        if key not in cfg or not isinstance(cfg[key], list):
            continue
        lst = list(cfg[key])
        if model_kind == "gsq":
            lst = set_arg(lst, "--pack", GSQ_PACK)
            lst = set_arg(lst, "--native", GSQ_TRUNK)
            lst = set_arg(lst, "--native-dense-gguf", GSQ_TRUNK)
        lst = set_arg(lst, "--max-context", "131072")
        lst = set_arg(lst, "--kv", "int8")
        lst = set_arg(lst, "--kv-resident", "20480")
        lst = set_arg(lst, "--kv-grow", None)
        lst = set_arg(lst, "--vram-reserve-mib", str(vram_resv))
        lst = set_arg(lst, "--resident-budget-gib", str(res_budget))
        lst = set_arg(lst, "--pool-workers", str(pool_workers))
        lst = set_arg(lst, "--adapt-async", "1" if adapt_async else None)
        lst = set_arg(lst, "--spec", str(spec))
        lst = set_arg(lst, "--draft-conf", str(draft_conf) if draft_conf is not None else None)
        cfg[key] = lst

    if drafter == "dflash2":
        cfg["drafting"] = "dflash2"
        cfg.pop("qwen4_mtp_mode", None)
        cfg.pop("qwen4_mtp", None)
        cfg.pop("mtp", None)
        cfg["dflash2"] = {
            "pack": DF2_PACK,
            "family": "qwen4",
            "tap": "block-input",
        }
    else:
        cfg["drafting"] = "off"
        cfg["qwen4_mtp"] = MTP_1207_Q2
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
        (r"(?:strata mtp:|DFlash2 drafter on)[^\r\n]*", "drafter_line"),
        (r"adaptive[^\r\n]*", "adapt_line"),
        (r"resident RAM:[^\r\n]*", "resident_line"),
        (r"(\d+) MiB of VRAM free with everything loaded", "vram_free_loaded"),
    ]:
        ms = re.findall(pat, txt, re.I)
        if ms:
            hl[key] = ms[-1] if isinstance(ms[-1], str) else str(ms[-1])
    blobs = [int(x) for x in re.findall(r"(\d+) blob reads from the file", txt)]
    hl["total_file_blobs"] = sum(blobs)
    hl["verify_timeouts"] = len(re.findall(r"timed out|timeout", txt, re.I))
    return hl


def run_one(cfg_spec: dict) -> dict:
    run_id = cfg_spec["run_id"]
    title = cfg_spec["title"]
    print(f"\n==================== {run_id}: {title} ====================", flush=True)
    cfg_path = make_cfg(
        cfg_spec["base_path"],
        run_id,
        model_kind=cfg_spec["model_kind"],
        vram_resv=cfg_spec["vram_resv"],
        res_budget=cfg_spec["res_budget"],
        pool_workers=cfg_spec["pool_workers"],
        adapt_async=cfg_spec["adapt_async"],
        env_overrides=cfg_spec["env_overrides"],
        drafter=cfg_spec["drafter"],
        spec=cfg_spec["spec"],
        draft_conf=cfg_spec.get("draft_conf"),
    )
    cmd = [
        STRATA_PY, HARNESS,
        "--strata-root", CTRL_0177,
        "--config", str(cfg_path),
        "--port", "18080",
        "--out-dir", str(OUT_DIR),
        "--run-id", run_id,
        "--title", title,
        "--engine-label", "Strata 0.1.77 (0.2.29)",
        "--quant-label", cfg_spec["quant_label"],
        "--draft-label", cfg_spec["draft_label"],
        "--context-label", "128K (res 20K)",
        "--kv-label", "int8",
        "--skip-pelican",
        "--speed-only",
    ]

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
            "cold_s": (br.get("startup") or {}).get("cold_load_s"),
            "code_tps": (t.get("speed_code", {}).get("engine_stats") or {}).get("engine_decode_tps") or t.get("speed_code", {}).get("wall_decode_tps"),
            "code_acc": (t.get("speed_code", {}).get("engine_stats") or {}).get("draft_accept_pct"),
            "code_hit": (t.get("speed_code", {}).get("engine_stats") or {}).get("gpu_cache_hit_pct"),
            "prose_tps": (t.get("speed_prose", {}).get("engine_stats") or {}).get("engine_decode_tps") or t.get("speed_prose", {}).get("wall_decode_tps"),
            "prose_acc": (t.get("speed_prose", {}).get("engine_stats") or {}).get("draft_accept_pct"),
            "prose_hit": (t.get("speed_prose", {}).get("engine_stats") or {}).get("gpu_cache_hit_pct"),
            "pf4k_tps": (t.get("prefill_4k", {}).get("engine_stats") or {}).get("engine_prefill_tps"),
            "vram_peak_mib": max(vrams) if vrams else None,
            "ram_min_gib": round(min(rams), 2) if rams else None,
            "temp_max_c": max(temps) if temps else None,
            "power_max_w": max(pwrs) if pwrs else None,
        }
    print(f"[SUMMARY {run_id}] rc={rc} dt={dt}s | {json.dumps(summary.get('metrics'), ensure_ascii=False)}", flush=True)
    print(f"[LOG HL  {run_id}] {json.dumps(hl, ensure_ascii=False)}", flush=True)
    time.sleep(3)
    return summary


def main() -> int:
    iq4_env = {
        "STRATA_RESIDENT_PIN": "0",
        "STRATA_RAM_KEEP_GIB": "1",
        "STRATA_RESIDENT_HEADROOM_GIB": "1",
    }
    iq4_overlap_env = {
        **iq4_env,
        "STRATA_ADAPT_OVERLAP_RESIDENT": "1",
    }
    pinned_env = {
        "STRATA_RESIDENT_PIN": "1",
        "STRATA_RAM_KEEP_GIB": "3",
        "STRATA_RESIDENT_HEADROOM_GIB": "3",
    }

    runs = [
        dict(
            run_id="S77_A_IQ4_1207MTP_Overlap",
            title="UD-IQ4_XS 128K | 0.1.77 + 1207 Q2 MTP + ADAPT_OVERLAP_RESIDENT=1 (w6, resv 448)",
            base_path=BASE_IQ4, model_kind="iq4", quant_label="UD-IQ4_XS", draft_label="1207 MTP Q2+106K",
            vram_resv=448, res_budget=16.2, pool_workers=6, adapt_async=False,
            env_overrides=iq4_overlap_env, drafter="mtp_1207_q2", spec=4,
        ),
        dict(
            run_id="S77_B_IQ4_DFlash2_Async",
            title="UD-IQ4_XS 128K | 0.1.77 + DFlash2 (spec 6, conf 0.50) + adapt-async 1 (w6, resv 448)",
            base_path=BASE_IQ4, model_kind="iq4", quant_label="UD-IQ4_XS", draft_label="DFlash2 Q4_0 (0.1.77)",
            vram_resv=448, res_budget=16.2, pool_workers=6, adapt_async=True,
            env_overrides=iq4_env, drafter="dflash2", spec=6, draft_conf=0.50,
        ),
        dict(
            run_id="S77_C_GSQ_1207Q2MTP_Daily",
            title="GSQ-RCO-IQ3_XXS 128K | 0.1.77 + 1207 Q2 MTP + adapt-async 1 (Pinned 11.5G, w6, resv 896)",
            base_path=BASE_IQ3, model_kind="gsq", quant_label="GSQ-RCO-IQ3_XXS", draft_label="1207 MTP Q2+106K",
            vram_resv=896, res_budget=11.5, pool_workers=6, adapt_async=True,
            env_overrides=pinned_env, drafter="mtp_1207_q2", spec=4,
        ),
        dict(
            run_id="S77_D_GSQ_1207Q2MTP_Max",
            title="GSQ-RCO-IQ3_XXS 128K | 0.1.77 + 1207 Q2 MTP + adapt-async 1 (Pinned 11.5G, w6, resv 448)",
            base_path=BASE_IQ3, model_kind="gsq", quant_label="GSQ-RCO-IQ3_XXS", draft_label="1207 MTP Q2+106K",
            vram_resv=448, res_budget=11.5, pool_workers=6, adapt_async=True,
            env_overrides=pinned_env, drafter="mtp_1207_q2", spec=4,
        ),
        dict(
            run_id="S77_E_GSQ_DFlash2_Max",
            title="GSQ-RCO-IQ3_XXS 128K | 0.1.77 + DFlash2 (spec 6, conf 0.50) + adapt-async 1 (Pinned 11.5G, w6, resv 448)",
            base_path=BASE_IQ3, model_kind="gsq", quant_label="GSQ-RCO-IQ3_XXS", draft_label="DFlash2 Q4_0 (0.1.77)",
            vram_resv=448, res_budget=11.5, pool_workers=6, adapt_async=True,
            env_overrides=pinned_env, drafter="dflash2", spec=6, draft_conf=0.50,
        ),
        dict(
            run_id="S77_F_IQ3_1207Q2MTP_Daily",
            title="UD-IQ3_XXS 128K | 0.1.77 + 1207 Q2 MTP + adapt-async 1 (Pinned 12.0G, w6, resv 896)",
            base_path=BASE_IQ3, model_kind="iq3", quant_label="UD-IQ3_XXS", draft_label="1207 MTP Q2+106K",
            vram_resv=896, res_budget=12.0, pool_workers=6, adapt_async=True,
            env_overrides=pinned_env, drafter="mtp_1207_q2", spec=4,
        ),
    ]

    out_json = RAW_DIR / "strata_0177_4e_summary.json"
    all_res = json.loads(out_json.read_text(encoding="utf-8")) if out_json.exists() else []

    for r in runs:
        res = run_one(r)
        all_res = [x for x in all_res if x.get("run_id") != res["run_id"]] + [res]
        out_json.write_text(json.dumps(all_res, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n================ FINAL 6-CONFIG SPEED SCREEN COMPLETE ================", flush=True)
    for x in all_res:
        m = x.get("metrics") or {}
        hl = x.get("highlights") or {}
        print(
            f"{x['run_id']:28s} | rc={x['rc']} | Code={m.get('code_tps')} Prose={m.get('prose_tps')} "
            f"PF4K={m.get('pf4k_tps')} Hit={m.get('code_hit')}/{m.get('prose_hit')} "
            f"VRAM={m.get('vram_peak_mib')} RAM={m.get('ram_min_gib')} "
            f"T={m.get('temp_max_c')}C P={m.get('power_max_w')}W TO={hl.get('verify_timeouts')} Blobs={hl.get('total_file_blobs')}",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
