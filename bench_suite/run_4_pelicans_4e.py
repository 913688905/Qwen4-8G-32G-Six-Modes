#!/usr/bin/env python3
"""Run 4 updated standardized 128K Pelican-riding-a-bicycle SVG cards for final Mode 1/2/3 lock-in:
  1. Pelican_Basalt4d_Daily    : Basalt 0.7.1 NVFP4 (HB10: MTP resv 896, adapt 1/12/0.85, w11) - 30題 90% 零超時高智商主力
  2. Pelican_Basalt4d_Extreme  : Basalt 0.7.1 NVFP4 (HB9: DFlash2 resv 1152, spec 5, adapt 64/64/0.70, w11) - 峰值 189.3 t/s 極限爆發
  3. Pelican_Strata0177_Daily  : Strata 0.1.77 GSQ-RCO-IQ3_XXS (S77_C: 1207 新MTP, Pinned 11.5G, resv 896, w6) - 日常超省資源・散文王
  4. Pelican_Strata0177_Extreme: Strata 0.1.77 GSQ-RCO-IQ3_XXS (HB11/S77_E: DFlash2 conf 0.50, Pinned 11.5G, resv 448, w6) - 零超時全場均速王 134.8 t/s

Exact same prompt, max_tokens=6144 (8192 fallback), temp=0.4, effort=high as P0_v0_baseline_pelican_card.png!
Saves cards + new 2x2 grid & 5-card strip into <BENCH_DATA_ROOT>\07_鵜鶘測試合集_影片對比專用\.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import psutil
import requests
from PIL import Image, ImageDraw, ImageFont

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, r"<BENCH_DATA_ROOT>\_bench_suite")
import bench_runner as br  # noqa: E402

NO_PROXY = {"http": None, "https": None}

CTRL_0177 = Path(r"<STRATA_CONTROL_DIR>")
STRATA_PY = CTRL_0177 / "python" / "python.exe"
BASALT_ROOT = Path(r"<BASALT_ROOT>")
BASALT_EXE = BASALT_ROOT / "bin" / "basalt.exe"
CUDA13_DLL_DIR = r"<USER_PROFILE>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda-cuda13"
BASALT_MODEL = r"<MODELS_ROOT>\basalt\models\Qwen4-35B-A3B-NVFP4.basalt"

GALLERY_DIR = Path(r"<BENCH_DATA_ROOT>\07_鵜鶘測試合集_影片對比專用")
WORK_DIR = GALLERY_DIR / "runs_4e_final"
WORK_DIR.mkdir(parents=True, exist_ok=True)

PELICAN_PROMPT = (
    "Generate an SVG of a pelican riding a bicycle. "
    "Output a single complete, self-contained <svg> block with clean vector shapes and clear details."
)


def kill_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    children = parent.children(recursive=True)
    for c in children:
        try:
            c.terminate()
        except Exception:
            pass
    try:
        parent.terminate()
    except Exception:
        pass
    _, alive = psutil.wait_procs(children + [parent], timeout=6)
    for p in alive:
        try:
            p.kill()
        except Exception:
            pass


def make_basalt_cfg(engine_overrides: dict) -> dict:
    engine = {
        "kv": "int8",
        "max-context": 131072,
        "ple-io": "direct",
        "drafter": "mtp",
        "spec": 8,
        "suffix-draft": 3,
        "vram-reserve-mib": 896,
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
                "model": BASALT_MODEL,
                "alias": "qwen4-35b-nvfp4",
                "max-running": 1,
                "fit-max-tokens": True,
                "idle-unload": 300,
                "reasoning-effort": "high",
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


def make_strata0177_cfg(src_json: Path, eng_log: Path) -> tuple[dict, dict]:
    cfg = json.loads(src_json.read_text(encoding="utf-8-sig"))
    cfg["log"] = str(eng_log)
    cfg["port"] = 18080
    cfg["cwd"] = str(CTRL_0177)
    cfg["lazy_load"] = False
    cfg["effort"] = "high"
    cfg["thinking"] = "on"
    if isinstance(cfg.get("user_defaults"), dict):
        cfg["user_defaults"]["lazy_load"] = False
        cfg["user_defaults"]["effort"] = "high"
        cfg["user_defaults"]["thinking"] = "on"
    extra_env = {str(k): str(v) for k, v in (cfg.get("env") or {}).items()}
    return cfg, extra_env


def run_pelican_one(
    run_id: str,
    title: str,
    engine_kind: str,  # "basalt" | "strata0177"
    meta_line1: str,
    bench_ref_line: str,
    *,
    basalt_overrides: dict | None = None,
    strata_src: Path | None = None,
) -> dict:
    print(f"\n{'='*76}\n>>> PELICAN 4E: {run_id} ({title})\n{'='*76}", flush=True)
    cfg_path = WORK_DIR / f"{run_id}_cfg.json"
    srv_log = WORK_DIR / f"{run_id}_server.log"
    eng_log = WORK_DIR / f"{run_id}_engine.log"
    for lp in (srv_log, eng_log):
        if lp.exists():
            lp.unlink()

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"

    if engine_kind == "basalt":
        cfg = make_basalt_cfg(basalt_overrides or {})
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        env["PATH"] = CUDA13_DLL_DIR + os.pathsep + env.get("PATH", "")
        cmd = [str(BASALT_EXE), "serve", "--config", str(cfg_path), "--python", str(STRATA_PY)]
        cwd = str(BASALT_ROOT)
        model_id = "qwen4-35b-nvfp4"
        log_target = eng_log
    else:
        assert strata_src is not None
        cfg, extra_env = make_strata0177_cfg(strata_src, eng_log)
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        env.update(extra_env)
        cmd = [
            str(STRATA_PY), "-m", "serve.server",
            "--engine", "strata",
            "--config", str(cfg_path),
            "--host", "127.0.0.1",
            "--port", "18080",
            "--min-free-vram-mib", "4500",
        ]
        cwd = str(CTRL_0177)
        model_id = cfg.get("model_name", "qwen4")
        log_target = srv_log

    t0 = time.perf_counter()
    with open(log_target, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=lf, stderr=subprocess.STDOUT)

    result_record: dict = {"run_id": run_id, "title": title, "engine_kind": engine_kind, "ok": False}
    try:
        deadline = t0 + 180
        loaded = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"{run_id} exited early rc={proc.returncode}")
            try:
                r = requests.get("http://127.0.0.1:18080/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200 and r.json().get("loaded") is True:
                    loaded = True
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded:
            raise TimeoutError(f"{run_id} failed to load within 180s")

        load_s = round(time.perf_counter() - t0, 2)
        print(f"[{run_id}] Loaded in {load_s}s. Warming up...", flush=True)
        br.run_chat(
            "http://127.0.0.1:18080", model_id,
            [{"role": "user", "content": "Say OK."}],
            max_tokens=64, temperature=0.0, reasoning_effort="low", log_path=eng_log,
        )

        print(f"[{run_id}] Running Pelican SVG (max_tokens=6144, temp=0.4, effort=high)...", flush=True)
        t8 = br.run_chat(
            "http://127.0.0.1:18080", model_id,
            [{"role": "user", "content": PELICAN_PROMPT}],
            max_tokens=6144, temperature=0.4, reasoning_effort="high", log_path=eng_log,
        )
        if not re.search(r"<svg\b[\s\S]*?</svg>", t8.get("content") or "", re.I):
            print(f"[{run_id}] No complete </svg> in 6144 (finish={t8.get('finish_reason')}); retrying 8192...", flush=True)
            t8 = br.run_chat(
                "http://127.0.0.1:18080", model_id,
                [{"role": "user", "content": PELICAN_PROMPT}],
                max_tokens=8192, temperature=0.4, reasoning_effort="high", log_path=eng_log,
            )

        e8 = t8.get("engine_stats") or {}
        p_tps = round(float(e8.get("engine_decode_tps") or t8.get("wall_decode_tps") or 0), 1)
        total_s = round(float(t8.get("total_s") or 0), 1)
        temp_c = t8.get("gpu_peak_temp_c")
        power_w = t8.get("gpu_peak_power_w")
        vram_mib = t8.get("gpu_peak_vram_mib")
        ram_avail = t8.get("ram_avail_gib")

        meta_line2 = f"{bench_ref_line} | 鵜鶘 {p_tps} t/s ({total_s}s) | {temp_c}°C/{power_w}W"
        pel_meta = br.render_pelican(
            t8.get("content") or "",
            WORK_DIR,
            run_id=run_id,
            title=title,
            meta_line1=meta_line1,
            meta_line2=meta_line2,
        )
        result_record.update({
            "ok": bool(pel_meta.get("ok")),
            "load_s": load_s,
            "pelican_tps": p_tps,
            "wall_decode_tps": t8.get("wall_decode_tps"),
            "total_s": total_s,
            "comp_tokens": t8.get("completion_tokens"),
            "reasoning_len": len(t8.get("reasoning") or ""),
            "finish_reason": t8.get("finish_reason"),
            "peak_vram_mib": vram_mib,
            "peak_temp_c": temp_c,
            "peak_power_w": power_w,
            "ram_avail_gib": ram_avail,
            "pelican_render": pel_meta,
            "meta_line1": meta_line1,
            "meta_line2": meta_line2,
        })
        print(f"<<< DONE {run_id}: ok={result_record['ok']} tps={p_tps} total={total_s}s "
              f"comp={t8.get('completion_tokens')} svg={pel_meta.get('svg_bytes')}B "
              f"VRAM={vram_mib}MiB RAM={ram_avail}G T={temp_c}C/{power_w}W", flush=True)
    finally:
        print(f"[{run_id}] Unloading & tearing down server...", flush=True)
        try:
            requests.post("http://127.0.0.1:18080/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(2.5)
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader"],
                text=True, timeout=5,
            ).strip()
            print(f"[{run_id}] Post-teardown GPU: {out}", flush=True)
        except Exception:
            pass
    return result_record


def build_composites(records: list[dict]) -> dict:
    paths = {}
    cards = {}
    for rec in records:
        gp = (rec.get("pelican_render") or {}).get("gallery_path")
        if gp and Path(gp).exists():
            cards[rec["run_id"]] = Image.open(gp).convert("RGB")

    # 1. Final 2x2 Grid: Top = Basalt 4d (HB10 Daily | HB9 Extreme), Bottom = Strata 0.1.77 (S77_C Daily | HB11 Extreme)
    order_2x2 = [
        "Pelican_Basalt4d_Daily", "Pelican_Basalt4d_Extreme",
        "Pelican_Strata0177_Daily", "Pelican_Strata0177_Extreme",
    ]
    if all(k in cards for k in order_2x2):
        cw, ch = cards[order_2x2[0]].size
        pad = 28
        banner_h = 112
        W = cw * 2 + pad * 3
        H = banner_h + ch * 2 + pad * 3
        canvas = Image.new("RGB", (W, H), (11, 15, 25))
        draw = ImageDraw.Draw(canvas)
        try:
            f_h1 = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 38)
            f_sub = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 22)
        except Exception:
            f_h1 = f_sub = ImageFont.load_default()
        draw.text((pad, 20), "Qwen4-35B-A3B 終極鵜鶘對比：Basalt 0.7.1（4d）vs Strata 0.2.29 / 0.1.77（128K 滿窗）", fill=(248, 250, 252), font=f_h1)
        draw.text((pad, 72), "RTX 5060 Laptop 8GB + 32GB DDR5｜完全同口徑 Prompt / temp=0.4 / effort=high｜上排 Basalt 4d・下排 Strata 0.1.77 GSQ-RCO", fill=(148, 163, 184), font=f_sub)
        positions = [
            (pad, banner_h + pad),
            (pad * 2 + cw, banner_h + pad),
            (pad, banner_h + pad * 2 + ch),
            (pad * 2 + cw, banner_h + pad * 2 + ch),
        ]
        for k, (x, y) in zip(order_2x2, positions):
            canvas.paste(cards[k], (x, y))
        out_2x2 = GALLERY_DIR / "compare_4_modes_Basalt4d_vs_Strata0177_2x2.png"
        canvas.save(out_2x2)
        paths["grid_2x2"] = str(out_2x2)

    # 2. 5-Card Strip with P0_v0 Baseline
    p0_path = GALLERY_DIR / "P0_v0_baseline_pelican_card.png"
    strip_keys = []
    if p0_path.exists():
        cards["P0_v0_baseline"] = Image.open(p0_path).convert("RGB")
        strip_keys.append("P0_v0_baseline")
    for k in ["Pelican_Strata0177_Daily", "Pelican_Strata0177_Extreme", "Pelican_Basalt4d_Daily", "Pelican_Basalt4d_Extreme"]:
        if k in cards:
            strip_keys.append(k)
    if len(strip_keys) >= 4:
        sw = 640
        sh = int(round(1164 * (sw / 1024)))
        pad = 22
        banner_h = 94
        W = sw * len(strip_keys) + pad * (len(strip_keys) + 1)
        H = banner_h + sh + pad * 2
        strip = Image.new("RGB", (W, H), (11, 15, 25))
        draw = ImageDraw.Draw(strip)
        try:
            f_h1 = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 34)
            f_sub = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 20)
        except Exception:
            f_h1 = f_sub = ImageFont.load_default()
        draw.text((pad, 14), "Qwen4-35B-A3B 終極 5 檔鵜鶘橫向對比（原始基準 79 t/s → Strata 0.1.77×2 → Basalt 4d×2）", fill=(248, 250, 252), font=f_h1)
        draw.text((pad, 56), "相同 Prompt・temp=0.4・effort=high｜所有新檔皆為 128K 滿窗配置｜RTX 5060 Laptop 8GB", fill=(148, 163, 184), font=f_sub)
        for idx, k in enumerate(strip_keys):
            im = cards[k].resize((sw, sh), Image.Resampling.LANCZOS)
            strip.paste(im, (pad + idx * (sw + pad), banner_h + pad))
        out_strip = GALLERY_DIR / "compare_5_cards_final_showdown_strip.png"
        strip.save(out_strip)
        paths["strip_5cards"] = str(out_strip)

    return paths


def main() -> int:
    records = []

    # 1. Basalt 4d Daily / High-IQ Lossless King (HB10: MTP resv 896, adapt 1/12/0.85, w11)
    records.append(run_pelican_one(
        "Pelican_Basalt4d_Daily",
        "Basalt 4d 標準高智商主力（HB10 零超時・128K）",
        "basalt",
        "Basalt 0.7.1 | NVFP4 (MTP, resv 896, adapt 1/12/0.85, w11) | 128K | KV int8",
        "30題 27/30 (90.0%) | 均速 107.5 t/s | 20K讀題 5294 | 0超時",
        basalt_overrides={"drafter": "mtp", "spec": 8, "vram-reserve-mib": 896, "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85, "pool-workers": 11},
    ))

    # 2. Basalt 4d Extreme DFlash2 Burst King (HB9: DFlash2 resv 1152, spec 5, adapt 64/64/0.70, w11)
    records.append(run_pelican_one(
        "Pelican_Basalt4d_Extreme",
        "Basalt 4d 極限爆發版（HB9 DFlash2・峰值189・128K）",
        "basalt",
        "Basalt 0.7.1 | NVFP4 (DFlash2, resv 1152, spec 5, adapt 64/64, w11) | 128K | KV int8",
        "30題均速 133.6 / 峰值 189.3 t/s | 20K讀題 5948",
        basalt_overrides={"drafter": "dflash2", "spec": 5, "vram-reserve-mib": 1152, "adapt-every": 64, "adapt-swaps": 64, "adapt-decay": 0.70, "pool-workers": 11},
    ))

    # 3. Strata 0.1.77 Daily Ultra-Light & Prose King (S77_C: GSQ-RCO-IQ3_XXS + 1207 新MTP, resv 896, 6173 MiB VRAM, 7.7G free RAM)
    records.append(run_pelican_one(
        "Pelican_Strata0177_Daily",
        "Strata 0.2.29 日常省資源檔（GSQ 1207新MTP・128K）",
        "strata0177",
        "Strata 0.1.77 | GSQ-RCO-IQ3_XXS (1207 Q2 MTP, Pinned 11.5G, resv 896) | 128K",
        "Code 107.7 / Prose 92.5 t/s | 留7.7G RAM & 2G VRAM | 0超時",
        strata_src=Path(r"<BENCH_DATA_ROOT>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ\raw\S77_C_GSQ_1207Q2MTP_Daily_base_cfg.json"),
    ))

    # 4. Strata 0.1.77 Zero-Timeout Speed King (HB11 / S77_E: GSQ-RCO-IQ3_XXS + DFlash2 conf 0.50, resv 448, 30題 134.8 t/s, 0超時!)
    records.append(run_pelican_one(
        "Pelican_Strata0177_Extreme",
        "Strata 0.2.29 零超時極速王（GSQ DFlash2・128K）",
        "strata0177",
        "Strata 0.1.77 | GSQ-RCO-IQ3_XXS (DFlash2 conf 0.50, Pinned 11.5G, resv 448) | 128K",
        "30題均速 134.8 / 峰值 169.7 t/s | 留7.7G RAM | 0超時",
        strata_src=Path(r"<BENCH_DATA_ROOT>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ\raw\S77_E_GSQ_DFlash2_Max_base_cfg.json"),
    ))

    comp = build_composites(records)
    out_json = WORK_DIR / "pelican_4e_final_summary.json"
    out_json.write_text(json.dumps({"records": records, "composites": comp}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL 4 FINAL PELICANS + COMPOSITES COMPLETE -> {out_json}", flush=True)
    print("Composites:", json.dumps(comp, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
