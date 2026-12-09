#!/usr/bin/env python3
"""Run 4 standardized Pelican-riding-a-bicycle SVG tests (exact same prompt, params, and rendering
pipeline as P0_v0_baseline_pelican_card.png):
  1. Pelican_Basalt_Daily    : Basalt 0.7.1 NVFP4 (平時用・無損穩健主力 128K, S4J resv 896, MTP w10)
  2. Pelican_Basalt_MaxSpeed : Basalt 0.7.1 NVFP4 (滿速用・極速壓榨版 128K, B3 resv 448, MTP w10 + relax 0.20 + prior 0.75)
  3. Pelican_Strata_Daily    : Strata 0.1.75.1 UD-IQ3_XXS (平時用・多工省記憶體 128K, Pinned 12G + 106K MTP, resv 1024)
  4. Pelican_Strata_MaxSpeed : Strata 0.1.75.1 UD-IQ4_XS (滿速用・4-bit 破牆滿血 128K, PIN=0 16.2G + 106K MTP, resv 448)

Saves individual .svg / .png / _pelican_card.png + summary JSON + stitched 2x2 grid & 5-card strip
into <BENCH_DATA_ROOT>\07_鵜鶘測試合集_影片對比專用\.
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

STRATA_ROOT = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current")
STRATA_PY = STRATA_ROOT / "python" / "python.exe"
BASALT_ROOT = Path(r"<BASALT_ROOT>")
BASALT_EXE = BASALT_ROOT / "bin" / "basalt.exe"
CUDA13_DLL_DIR = r"<USER_PROFILE>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.75.1-windows-x86_64-cuda-cuda13"
BASALT_MODEL = r"<MODELS_ROOT>\basalt\models\Qwen4-35B-A3B-NVFP4.basalt"

GALLERY_DIR = Path(r"<BENCH_DATA_ROOT>\07_鵜鶘測試合集_影片對比專用")
WORK_DIR = GALLERY_DIR / "runs_4modes"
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


def make_basalt_cfg(overrides: dict) -> dict:
    engine = {
        "kv": "int8",
        "max-context": 131072,
        "ple-io": "direct",
        "drafter": "mtp",
        "spec": 8,
        "suffix-draft": 3,
        "vram-reserve-mib": 896,
        "pool-workers": 10,
        "checkpoint-pool-mib": 512,
        "ram-reserve-mib": 1024,
        "resident-experts": True,
        "adapt-every": 4,
        "adapt-swaps": 48,
        "adapt-decay": 0.8,
    }
    engine.update(overrides)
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


def make_strata_cfg(src_json: Path, *, vram_reserve: int, eng_log: Path, pin_zero: bool) -> tuple[dict, dict]:
    cfg = json.loads(src_json.read_text(encoding="utf-8-sig"))
    # Update --vram-reserve-mib in args & args_written
    for key in ("args", "args_written"):
        if isinstance(cfg.get(key), list):
            arr = list(cfg[key])
            for i in range(len(arr) - 1):
                if arr[i] == "--vram-reserve-mib":
                    arr[i + 1] = str(vram_reserve)
            cfg[key] = arr
    cfg["log"] = str(eng_log)
    cfg["port"] = 18080
    cfg["cwd"] = str(STRATA_ROOT)
    cfg["lazy_load"] = False
    cfg["effort"] = "high"
    cfg["thinking"] = "on"
    if isinstance(cfg.get("user_defaults"), dict):
        cfg["user_defaults"]["lazy_load"] = False
        cfg["user_defaults"]["effort"] = "high"
        cfg["user_defaults"]["thinking"] = "on"
    extra_env = {}
    if pin_zero:
        extra_env["STRATA_RESIDENT_PIN"] = "0"
    else:
        extra_env["STRATA_RESIDENT_PIN"] = "1"
    return cfg, extra_env


def run_pelican_one(
    run_id: str,
    title: str,
    engine_kind: str,  # "basalt" | "strata"
    meta_line1: str,
    bench_ref_line: str,
    *,
    basalt_overrides: dict | None = None,
    strata_src: Path | None = None,
    strata_vram_reserve: int = 1024,
    strata_pin_zero: bool = False,
) -> dict:
    print(f"\n{'='*76}\n>>> PELICAN TEST: {run_id} ({title})\n{'='*76}", flush=True)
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
        cfg, extra_env = make_strata_cfg(
            strata_src, vram_reserve=strata_vram_reserve, eng_log=eng_log, pin_zero=strata_pin_zero
        )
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
        cwd = str(STRATA_ROOT)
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
                raise RuntimeError(f"{run_id} server exited early rc={proc.returncode}")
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
        # Short 32-token warmup so caches/graphs settle cleanly just like bench_runner
        br.run_chat(
            "http://127.0.0.1:18080", model_id,
            [{"role": "user", "content": "Say OK."}],
            max_tokens=64, temperature=0.0, reasoning_effort="low", log_path=eng_log,
        )

        # Official Pelican SVG test (exact same prompt & params as P0_v0 Baseline!)
        print(f"[{run_id}] Running Pelican SVG (max_tokens=6144, temp=0.4, effort=high)...", flush=True)
        t8 = br.run_chat(
            "http://127.0.0.1:18080", model_id,
            [{"role": "user", "content": PELICAN_PROMPT}],
            max_tokens=6144, temperature=0.4, reasoning_effort="high", log_path=eng_log,
        )

        # Guardrail: if no complete </svg> emitted within 6144 (e.g. long thinking), retry once with 8192
        if not re.search(r"<svg\b[\s\S]*?</svg>", t8.get("content") or "", re.I):
            print(f"[{run_id}] No complete </svg> in 6144 tokens (finish={t8.get('finish_reason')}); retrying with max_tokens=8192...", flush=True)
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
                text=True, timeout=5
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

    # 1. 2x2 Grid: Top row = Basalt (Daily | MaxSpeed), Bottom row = Strata (Daily | MaxSpeed)
    order_2x2 = [
        "Pelican_Basalt_Daily", "Pelican_Basalt_MaxSpeed",
        "Pelican_Strata_Daily", "Pelican_Strata_MaxSpeed",
    ]
    if all(k in cards for k in order_2x2):
        cw, ch = cards[order_2x2[0]].size  # 1024 x 1164
        pad = 28
        banner_h = 110
        W = cw * 2 + pad * 3
        H = banner_h + ch * 2 + pad * 3
        canvas = Image.new("RGB", (W, H), (11, 15, 25))
        draw = ImageDraw.Draw(canvas)
        try:
            f_h1 = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 38)
            f_sub = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 22)
        except Exception:
            f_h1 = f_sub = ImageFont.load_default()
        draw.text((pad, 20), "Qwen4-35B-A3B 鵜鶘騎單車 SVG 實測對比（Basalt NVFP4 vs Strata GGUF｜全 128K 滿窗）", fill=(248, 250, 252), font=f_h1)
        draw.text((pad, 70), "RTX 5060 Laptop 8GB + 32GB DDR5｜完全同口徑 Prompt / temp=0.4 / effort=high｜上排 Basalt 0.7.1・下排 Strata 0.1.75.1", fill=(148, 163, 184), font=f_sub)
        positions = [
            (pad, banner_h + pad),
            (pad * 2 + cw, banner_h + pad),
            (pad, banner_h + pad * 2 + ch),
            (pad * 2 + cw, banner_h + pad * 2 + ch),
        ]
        for k, (x, y) in zip(order_2x2, positions):
            canvas.paste(cards[k], (x, y))
        out_2x2 = GALLERY_DIR / "compare_4_modes_Basalt_vs_Strata_2x2.png"
        canvas.save(out_2x2)
        paths["grid_2x2"] = str(out_2x2)

    # 2. 5-Card Horizontal Strip (with P0_v0 Baseline!)
    p0_path = GALLERY_DIR / "P0_v0_baseline_pelican_card.png"
    strip_keys = []
    if p0_path.exists():
        cards["P0_v0_baseline"] = Image.open(p0_path).convert("RGB")
        strip_keys.append("P0_v0_baseline")
    for k in ["Pelican_Strata_Daily", "Pelican_Strata_MaxSpeed", "Pelican_Basalt_Daily", "Pelican_Basalt_MaxSpeed"]:
        if k in cards:
            strip_keys.append(k)
    if len(strip_keys) >= 4:
        # Scale each card to 640px wide for clean crisp 5-card horizontal video strip (3368 x 860)
        sw = 640
        sh = int(round(1164 * (sw / 1024)))
        pad = 22
        banner_h = 92
        W = sw * len(strip_keys) + pad * (len(strip_keys) + 1)
        H = banner_h + sh + pad * 2
        strip = Image.new("RGB", (W, H), (11, 15, 25))
        draw = ImageDraw.Draw(strip)
        try:
            f_h1 = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 34)
            f_sub = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 20)
        except Exception:
            f_h1 = f_sub = ImageFont.load_default()
        draw.text((pad, 14), "Qwen4-35B-A3B 優化前後 5 檔鵜鶘騎單車 SVG 橫向對比長圖（0.5 原始基準 → Strata×2 → Basalt×2）", fill=(248, 250, 252), font=f_h1)
        draw.text((pad, 56), "相同 Prompt・temp=0.4・effort=high｜所有新檔皆為 128K 滿窗配置｜RTX 5060 Laptop 8GB", fill=(148, 163, 184), font=f_sub)
        for idx, k in enumerate(strip_keys):
            im = cards[k].resize((sw, sh), Image.Resampling.LANCZOS)
            strip.paste(im, (pad + idx * (sw + pad), banner_h + pad))
        out_strip = GALLERY_DIR / "compare_5_cards_with_baseline_strip.png"
        strip.save(out_strip)
        paths["strip_5cards"] = str(out_strip)

    return paths


def main() -> int:
    records = []

    # 1. Basalt 平時用 (S4J: 128K, NVFP4, MTP w10, resv 896, pure lossless, 0 timeouts, 1G+ VRAM free)
    records.append(run_pelican_one(
        "Pelican_Basalt_Daily",
        "Basalt 平時用（無損穩健主力・128K）",
        "basalt",
        "Basalt 0.7.1 | NVFP4 (MTP 106K, resv 896, w10) | 128K | KV int8 Elastic",
        "Code 88.0 / 20K 88.0 t/s | 30題 93.1% | 0超時",
        basalt_overrides={"vram-reserve-mib": 896},
    ))

    # 2. Basalt 滿速用 (B3: 128K, NVFP4, MTP w10, resv 448, relax 0.20, prior 0.75)
    b_max = run_pelican_one(
        "Pelican_Basalt_MaxSpeed",
        "Basalt 滿速用（極速壓榨版・128K）",
        "basalt",
        "Basalt 0.7.1 | NVFP4 (MTP 106K, resv 448, w10, relax0.2+prior0.75) | 128K | KV int8",
        "Code 101.1 / 20K 98.9 t/s | 20K讀題 5318 t/s",
        basalt_overrides={"vram-reserve-mib": 448, "relaxed-drafting": 0.20, "route-prior": 0.75},
    )
    if not b_max.get("ok"):
        print("[Pelican_Basalt_MaxSpeed] Retrying with safe resv 576...", flush=True)
        b_max = run_pelican_one(
            "Pelican_Basalt_MaxSpeed",
            "Basalt 滿速用（極速壓榨版・128K）",
            "basalt",
            "Basalt 0.7.1 | NVFP4 (MTP 106K, resv 576, w10, relax0.2+prior0.75) | 128K | KV int8",
            "Code 101.1 / 20K 98.9 t/s | 20K讀題 5318 t/s",
            basalt_overrides={"vram-reserve-mib": 576, "relaxed-drafting": 0.20, "route-prior": 0.75},
        )
    records.append(b_max)

    # 3. Strata 平時用 (UD-IQ3_XXS + Pinned 12G + 106K CJK MTP, resv 1024, 128K, leaves 6G+ RAM & 1G+ VRAM)
    records.append(run_pelican_one(
        "Pelican_Strata_Daily",
        "Strata 平時用（日常多工省記憶體・128K）",
        "strata",
        "Strata 0.1.75.1 | UD-IQ3_XXS (106K CJK MTP, Pinned 12G, resv 1024) | 128K | KV int8",
        "Code 90.5 / 20K 88.7 t/s | 留6G+ RAM | 0超時",
        strata_src=Path(r"<BENCH_DATA_ROOT>\05b_Strata破牆優化與權威30題橫評\raw\HB2_Strata_IQ3_E2E_cfg.json"),
        strata_vram_reserve=1024,
        strata_pin_zero=False,
    ))

    # 4. Strata 滿速用 (UD-IQ4_XS + PIN=0 16.2G + 106K CJK MTP, resv 448, 128K, 0 blobs)
    records.append(run_pelican_one(
        "Pelican_Strata_MaxSpeed",
        "Strata 滿速用（4-bit 破牆滿血・128K）",
        "strata",
        "Strata 0.1.75.1 | UD-IQ4_XS (PIN=0 16.2G, 106K CJK MTP, resv 448) | 128K | KV int8",
        "Code 96.8 / Prose 90.7 / 20K 94.4 t/s | 0 blobs",
        strata_src=Path(r"<BENCH_DATA_ROOT>\05b_Strata破牆優化與權威30題橫評\raw\HB1_Strata_IQ4_E2B_cfg.json"),
        strata_vram_reserve=448,
        strata_pin_zero=True,
    ))

    comp = build_composites(records)
    out_json = WORK_DIR / "pelican_4modes_summary.json"
    out_json.write_text(json.dumps({"records": records, "composites": comp}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\nALL 4 PELICANS + COMPOSITES COMPLETE -> {out_json}", flush=True)
    print("Composites:", json.dumps(comp, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
