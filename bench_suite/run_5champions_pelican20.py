#!/usr/bin/env python3
"""Run the user's 20-era interactive 《鹈鹕测试》The Pelican Test prompt across all 5 locked Champions,
plus capture the final missing classic SVG Pelican card for Champion 5 (Strata 0.1.77 1M q4_0)
so both the 6-card classic SVG strip and the 5-champion 20-era HTML showcase are 100% complete!

5 Locked Champions:
  1. C1_Strata_Std  : Strata 0.1.77 | GSQ-RCO-IQ3_XXS + 1207 Q2 MTP (S77_C, 128K int8, resv 896)
  2. C2_Basalt_Std  : Basalt 0.7.1  | NVFP4 + MTP 106K (HB10, 128K int8, resv 896, adapt 1/12/0.85, w11)
  3. C3_Strata_Ext  : Strata 0.1.77 | GSQ-RCO-IQ3_XXS + DFlash2 c0.50 (HB11/S77_E, 128K int8, resv 448)
  4. C4_Basalt_Ext  : Basalt 0.7.1  | NVFP4 + DFlash2 (HB9/D4c, 128K int8, resv 1152, spec 5, adapt 64/64, w11)
  5. C5_Context_1M  : Strata 0.1.77 | GSQ-RCO-IQ3_XXS + 1207 Q2 MTP (L3/HB13, 1M q4_0, resv 1856, pf 1024, PIN=0)
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
import requests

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
OUT_DIR = GALLERY_DIR / "20時代互動鵜鶘測試_5冠王"
OUT_DIR.mkdir(parents=True, exist_ok=True)
RUNS_4E_DIR = GALLERY_DIR / "runs_4e_final"
RUNS_4E_DIR.mkdir(parents=True, exist_ok=True)

PORT = 18080
BASE_URL = f"http://127.0.0.1:{PORT}"

PELICAN20_SYSTEM = (
    "你是一位顶尖的创意编程（Creative Coding）与生成艺术开发者。\n"
    "请根据用户的《鹈鹕测试》创意描述，直接输出一个完整、单文件、双击即可在现代浏览器中运行的 `<!DOCTYPE html>` 页面代码"
    "（用 ```html ... ``` 包裹完整代码，不要输出任何额外解释）。\n"
    "技术与结构要求：\n"
    "1. 画面使用 p5.js（引入 `https://cdn.jsdelivr.net/npm/p5@1.9.4/lib/p5.min.js`，在标准 2D 画布中用程序笔触算法稳定实现 20 种画风，确保 100% 零报错渲染出丰富清晰的画面）。\n"
    "2. 音乐完全使用原生 Web Audio API 程序合成，随 20 个时代切换音阶/音色/节奏，并提供明显的声音开关按钮（点击页面任意处也可解锁音频）。\n"
    "3. 完整实现 20 幅不同时代的画与画框穿越转场：必须包含撒哈拉岩画、汉画像石、宋代山水、浮世绘、星月夜、呐喊、示波器、8-bit 游戏、蒸汽波，"
    "直到第 20 幅在代码编辑器里被一行行 SVG 画出来，其余时代按人类艺术史时间线补足至完整的 20 幅。\n"
    "4. 架构请保持优雅精炼（约 380–650 行）：用 20 元素的 ERAS 配置数组＋画框穿越动画＋「白鹈鹕骑自行车」风格化绘制函数（含车轮旋转、脚蹬联动与时代专属背景/笔触）＋底部时代标题字幕；"
    "支持自动连续巡游、键盘左右键/按钮切换 1–20 幅，以及 URL 参数 `?scene=0`..`?scene=19` 直接定位画作。\n"
    "5. 务必确保代码完整闭合至 `</html>`，零语法错误、零运行报错。"
)

PELICAN20_USER = (
    "《鹈鹕测试》The Pelican Test\n\n"
    "人类自古以来就痴迷于画鹈鹕骑自行车。——早在自行车被发明之前。\n\n"
    "一只白鹈鹕骑着自行车，穿过二十幅不同时代的画：从撒哈拉岩画、汉画像石、宋代山水，到浮世绘、星月夜、呐喊，再到示波器、8-bit 游戏、蒸汽波，最后在代码编辑器里被一行行 SVG 画了出来。每过一道画框，世界和鹈鹕都换一种画法。\n\n"
    "片中没有一张手绘图，也没有一秒录音——所有画面和音乐都由代码生成（p5.js + p5.brush + Web Audio）。\n\n"
    "截至目前，人类共提交了 20 份答卷。鹈鹕本人对此尚未发表评论。"
)

CLASSIC_SVG_PROMPT = (
    "Generate an SVG of a pelican riding a bicycle. "
    "Output a single complete, self-contained <svg> block with clean vector shapes and clear details."
)


class TelemetrySampler:
    def __init__(self, interval_s: float = 1.0):
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.peak_vram_mib = 0
        self.peak_temp_c = 0
        self.peak_power_w = 0.0
        self.min_ram_avail_gib = 999.0
        self.samples = 0

    def _sample_once(self) -> None:
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,temperature.gpu,power.draw", "--format=csv,noheader,nounits"],
                text=True,
                timeout=3,
            ).strip()
            parts = [p.strip() for p in out.split(",")]
            if len(parts) >= 3:
                vram = int(float(parts[0]))
                temp = int(float(parts[1]))
                pwr = float(parts[2])
                if vram > self.peak_vram_mib:
                    self.peak_vram_mib = vram
                if temp > self.peak_temp_c:
                    self.peak_temp_c = temp
                if pwr > self.peak_power_w:
                    self.peak_power_w = pwr
        except Exception:
            pass
        try:
            avail = psutil.virtual_memory().available / (1024 ** 3)
            if avail < self.min_ram_avail_gib:
                self.min_ram_avail_gib = avail
        except Exception:
            pass
        self.samples += 1

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._sample_once()
            self._stop.wait(self.interval_s)

    def start(self) -> None:
        self._sample_once()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> dict:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        self._sample_once()
        return {
            "peak_vram_mib": self.peak_vram_mib,
            "peak_temp_c": self.peak_temp_c,
            "peak_power_w": round(self.peak_power_w, 1),
            "min_ram_avail_gib": round(self.min_ram_avail_gib if self.min_ram_avail_gib < 900 else 0.0, 2),
            "samples": self.samples,
        }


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
                "idle-unload": 600,
                "reasoning-effort": "low",
            }
        ],
        "engine": engine,
        "server": {
            "host": "127.0.0.1",
            "port": PORT,
            "request-lines": True,
            "totals-file": "off",
        },
    }


def make_strata0177_cfg(src_json: Path, eng_log: Path) -> tuple[dict, dict]:
    cfg = json.loads(src_json.read_text(encoding="utf-8-sig"))
    cfg["log"] = str(eng_log)
    cfg["port"] = PORT
    cfg["cwd"] = str(CTRL_0177)
    cfg["lazy_load"] = False
    cfg["effort"] = "low"
    cfg["thinking"] = "on"
    cfg["engine_silence_s"] = 900
    if isinstance(cfg.get("user_defaults"), dict):
        cfg["user_defaults"]["lazy_load"] = False
        cfg["user_defaults"]["effort"] = "low"
        cfg["user_defaults"]["thinking"] = "on"
    extra_env = {str(k): str(v) for k, v in (cfg.get("env") or {}).items()}
    return cfg, extra_env


def extract_html(text: str) -> tuple[str, bool]:
    # Prefer fenced ```html ... ``` block
    m = re.search(r"```html\s*([\s\S]*?)```", text, re.I)
    if m:
        code = m.group(1).strip()
        return code, bool(re.search(r"</html>", code, re.I))
    # Fallback: raw <!DOCTYPE html> ... </html>
    m2 = re.search(r"(<!DOCTYPE\s+html[\s\S]*?</html>)", text, re.I)
    if m2:
        return m2.group(1).strip(), True
    m3 = re.search(r"(<html[\s\S]*?</html>)", text, re.I)
    if m3:
        return m3.group(1).strip(), True
    # Partial HTML if truncated
    m4 = re.search(r"(<!DOCTYPE\s+html[\s\S]*)", text, re.I)
    if m4:
        return m4.group(1).strip(), False
    return "", False


def analyze_html_features(html: str) -> dict:
    keywords = [
        "撒哈拉", "汉画像", "宋代", "浮世绘", "星月夜", "呐喊", "示波器", "8-bit", "蒸汽波", "SVG",
    ]
    found_kw = [k for k in keywords if k.lower() in html.lower()]
    has_p5 = ("p5.min.js" in html) or ("p5.js" in html) or ("function setup" in html) or ("new p5" in html)
    has_brush = "p5.brush" in html
    has_audio = ("AudioContext" in html) or ("webkitAudioContext" in html)
    has_scene_param = ("scene" in html) and ("URLSearchParams" in html or "location.search" in html)
    # Rough count of era entries (array items / switch cases)
    case_cnt = len(re.findall(r"\bcase\s+\d+\s*:", html))
    era_obj_cnt = len(re.findall(r"\{\s*(?:id|name|title|era)\s*:", html))
    return {
        "html_bytes": len(html.encode("utf-8")),
        "html_lines": len(html.splitlines()),
        "complete_html": bool(re.search(r"</html>", html, re.I)),
        "keywords_hit": len(found_kw),
        "keywords_total": len(keywords),
        "keywords_missing": [k for k in keywords if k not in found_kw],
        "has_p5": has_p5,
        "has_brush": has_brush,
        "has_web_audio": has_audio,
        "has_scene_param": has_scene_param,
        "case_count": case_cnt,
        "era_obj_count": era_obj_cnt,
    }


def parse_engine_decode_tps(log_path: Path, start_offset: int) -> tuple[float | None, int]:
    """Read new lines of engine log to extract last decode t/s and Strata SSD blob count."""
    if not log_path.exists():
        return None, 0
    raw = log_path.read_bytes()[start_offset:].decode("utf-8", errors="replace")
    tps = None
    # Strata pattern: decode 123.4 tok/s or gen 123.4 tok/s
    for pat in (
        r"generated\s+in\s+\d+\s+ms\s*\(([0-9]+(?:\.[0-9]+)?)\s*tok/s\)",
        r"\btg=\d+\s+([0-9]+(?:\.[0-9]+)?)\s*t/s",
        r"decode[^0-9]*([0-9]+(?:\.[0-9]+)?)\s*tok/s",
    ):
        matches = re.findall(pat, raw, re.I)
        if matches:
            tps = float(matches[-1])
            break
    blobs = 0
    bm = re.findall(r"file[_\s]*blobs?\s*[=:]\s*(\d+)", raw, re.I)
    if bm:
        blobs = sum(int(x) for x in bm)
    return tps, blobs


def post_chat_direct(
    model_id: str,
    messages: list[dict],
    *,
    max_tokens: int,
    temperature: float,
    reasoning_effort: str,
    timeout_s: int = 600,
) -> dict:
    payload: dict = {
        "model": model_id,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "top_p": 0.85 if reasoning_effort == "off" else 0.9,
        "reasoning_effort": reasoning_effort,
        "stream": False,
    }
    if reasoning_effort == "off":
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    t0 = time.perf_counter()
    r = requests.post(
        f"{BASE_URL}/v1/chat/completions",
        json=payload,
        timeout=timeout_s,
        proxies=NO_PROXY,
    )
    elapsed = time.perf_counter() - t0
    r.raise_for_status()
    j = r.json()
    choice = (j.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    usage = j.get("usage") or {}
    comp_tok = int(usage.get("completion_tokens") or 0)
    prompt_tok = int(usage.get("prompt_tokens") or 0)
    timings = j.get("timings") or {}
    pred_tps = timings.get("predicted_per_second")
    wall_tps = round(comp_tok / elapsed, 2) if elapsed > 0 and comp_tok > 0 else 0.0
    return {
        "content": msg.get("content") or "",
        "reasoning": msg.get("reasoning_content") or "",
        "finish_reason": choice.get("finish_reason"),
        "prompt_tokens": prompt_tok,
        "completion_tokens": comp_tok,
        "elapsed_s": round(elapsed, 2),
        "wall_tps": wall_tps,
        "timings_tps": round(float(pred_tps), 2) if pred_tps else None,
    }


def run_champion(spec: dict) -> dict:
    cid = spec["id"]
    label = spec["label"]
    engine_kind = spec["engine_kind"]
    html_filename = spec["html_filename"]
    print(f"\n{'='*80}\n>>> CHAMPION {cid}: {label}\n{'='*80}", flush=True)

    cfg_path = OUT_DIR / f"{cid}_cfg.json"
    srv_log = OUT_DIR / f"{cid}_server.log"
    eng_log = OUT_DIR / f"{cid}_engine.log"
    for lp in (srv_log, eng_log):
        if lp.exists():
            lp.unlink()

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"

    if engine_kind == "basalt":
        cfg = make_basalt_cfg(spec["basalt_overrides"])
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        env["PATH"] = CUDA13_DLL_DIR + os.pathsep + env.get("PATH", "")
        cmd = [str(BASALT_EXE), "serve", "--config", str(cfg_path), "--python", str(STRATA_PY)]
        cwd = str(BASALT_ROOT)
        model_id = "qwen4-35b-nvfp4"
        log_target = eng_log
    else:
        cfg, extra_env = make_strata0177_cfg(Path(spec["strata_src"]), eng_log)
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        env.update(extra_env)
        cmd = [
            str(STRATA_PY), "-m", "serve.server",
            "--engine", "strata",
            "--config", str(cfg_path),
            "--host", "127.0.0.1",
            "--port", str(PORT),
            "--min-free-vram-mib", "4500",
        ]
        cwd = str(CTRL_0177)
        model_id = cfg.get("model_name", "qwen4")
        log_target = srv_log

    t0 = time.perf_counter()
    with open(log_target, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=lf, stderr=subprocess.STDOUT)

    rec: dict = {
        "id": cid,
        "label": label,
        "short_title": spec["short_title"],
        "engine_kind": engine_kind,
        "html_file": str(OUT_DIR / html_filename),
        "ok": False,
    }
    try:
        deadline = t0 + 210
        loaded = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"{cid} exited early rc={proc.returncode}")
            try:
                r = requests.get(f"{BASE_URL}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200 and r.json().get("loaded") is True:
                    loaded = True
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded:
            raise TimeoutError(f"{cid} failed to load within 210s")

        load_s = round(time.perf_counter() - t0, 2)
        print(f"[{cid}] Loaded in {load_s}s. Warming up...", flush=True)
        post_chat_direct(
            model_id,
            [{"role": "user", "content": "Say OK."}],
            max_tokens=32,
            temperature=0.0,
            reasoning_effort="low",
            timeout_s=120,
        )

        # --- MAIN RUN: 20-era Interactive Pelican Test ---
        best_res = None
        best_html = ""
        best_complete = False
        best_tel = {}
        best_eng_tps = None
        best_blobs = 0

        for attempt in (1, 2):
            off = eng_log.stat().st_size if eng_log.exists() else 0
            tel = TelemetrySampler(1.0)
            tel.start()
            print(f"[{cid}] Generating 20-Era Pelican Test HTML (attempt {attempt}, max_tokens=12288, effort=off, temp=0.65)...", flush=True)
            try:
                res = post_chat_direct(
                    model_id,
                    [
                        {"role": "system", "content": PELICAN20_SYSTEM},
                        {"role": "user", "content": PELICAN20_USER},
                    ],
                    max_tokens=12288,
                    temperature=0.65,
                    reasoning_effort="off",
                    timeout_s=660,
                )
            except Exception as exc:
                tel_stats = tel.stop()
                print(f"[{cid}] attempt {attempt} ERROR: {exc}", flush=True)
                best_res = {"content": "", "reasoning": "", "finish_reason": f"error: {exc}", "prompt_tokens": 0, "completion_tokens": 0, "elapsed_s": 0.0, "wall_tps": 0.0, "timings_tps": None}
                best_tel = tel_stats
                time.sleep(3.0)
                continue
            else:
                tel_stats = tel.stop()

            eng_tps, blobs = parse_engine_decode_tps(eng_log, off)
            html_code, is_complete = extract_html(res["content"])
            print(
                f"[{cid}] attempt {attempt}: finish={res['finish_reason']} comp={res['completion_tokens']} "
                f"elapsed={res['elapsed_s']}s wall={res['wall_tps']} t/s eng={eng_tps} "
                f"html={len(html_code)}c complete={is_complete} "
                f"VRAM={tel_stats['peak_vram_mib']}M RAM={tel_stats['min_ram_avail_gib']}G "
                f"T={tel_stats['peak_temp_c']}C/{tel_stats['peak_power_w']}W",
                flush=True,
            )
            best_res = res
            best_html = html_code
            best_complete = is_complete
            best_tel = tel_stats
            best_eng_tps = eng_tps
            best_blobs = blobs
            if is_complete and len(html_code) > 4000:
                break
            print(f"[{cid}] Incomplete/short HTML; retrying once...", flush=True)

        html_path = OUT_DIR / html_filename
        if best_html:
            html_path.write_text(best_html, encoding="utf-8")
        raw_path = OUT_DIR / f"{cid}_raw.json"
        raw_path.write_text(
            json.dumps({"response": best_res, "telemetry": best_tel}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        feats = analyze_html_features(best_html)
        decode_tps = round(
            float(best_res.get("timings_tps") or best_eng_tps or best_res.get("wall_tps") or 0.0), 1
        )
        rec.update({
            "ok": bool(best_html and best_complete),
            "load_s": load_s,
            "decode_tps": decode_tps,
            "wall_tps": best_res["wall_tps"],
            "engine_tps": best_eng_tps,
            "elapsed_s": best_res["elapsed_s"],
            "prompt_tokens": best_res["prompt_tokens"],
            "completion_tokens": best_res["completion_tokens"],
            "reasoning_chars": len(best_res["reasoning"]),
            "finish_reason": best_res["finish_reason"],
            "ssd_blobs": best_blobs,
            **best_tel,
            **feats,
        })

        # --- BONUS for Champion 5 (1M): also shoot the missing classic 1-shot SVG Pelican card! ---
        if spec.get("also_classic_svg"):
            print(f"\n[{cid}] Also capturing classic 1-shot SVG Pelican Card for 6-card strip...", flush=True)
            t8 = br.run_chat(
                BASE_URL,
                model_id,
                [{"role": "user", "content": CLASSIC_SVG_PROMPT}],
                max_tokens=6144,
                temperature=0.4,
                reasoning_effort="high",
                log_path=eng_log,
            )
            if not re.search(r"<svg\b[\s\S]*?</svg>", t8.get("content") or "", re.I):
                print(f"[{cid}] Classic SVG incomplete at 6144; retrying 8192...", flush=True)
                t8 = br.run_chat(
                    BASE_URL,
                    model_id,
                    [{"role": "user", "content": CLASSIC_SVG_PROMPT}],
                    max_tokens=8192,
                    temperature=0.4,
                    reasoning_effort="high",
                    log_path=eng_log,
                )
            e8 = t8.get("engine_stats") or {}
            p_tps = round(float(e8.get("engine_decode_tps") or t8.get("wall_decode_tps") or 0), 1)
            total_s = round(float(t8.get("total_s") or 0), 1)
            temp_c = t8.get("gpu_peak_temp_c")
            power_w = t8.get("gpu_peak_power_w")
            vram_mib = t8.get("gpu_peak_vram_mib")
            ram_avail = t8.get("ram_avail_gib")
            meta_line1 = "Strata 0.1.77 | GSQ-RCO-IQ3_XXS (1207 Q2 MTP, resv 1856, PIN=0) | 原生 1M | KV q4_0"
            meta_line2 = f"961K 8/8命中 0%幻覺 | 30題 26/30 (86.7%) | 0 SSD讀盤 | 鵜鶘 {p_tps} t/s ({total_s}s) | {temp_c}°C/{power_w}W"
            pel_meta = br.render_pelican(
                t8.get("content") or "",
                RUNS_4E_DIR,
                run_id="Pelican_Strata0177_1M_q4",
                title="Strata 0.2.29 原生 1M 百萬上下文冠軍（L3 / HB13）",
                meta_line1=meta_line1,
                meta_line2=meta_line2,
            )
            rec["classic_svg_card"] = {
                "ok": bool(pel_meta.get("ok")),
                "pelican_tps": p_tps,
                "total_s": total_s,
                "comp_tokens": t8.get("completion_tokens"),
                "peak_vram_mib": vram_mib,
                "peak_temp_c": temp_c,
                "peak_power_w": power_w,
                "ram_avail_gib": ram_avail,
                "pelican_render": pel_meta,
            }
            print(
                f"[{cid}] Classic SVG DONE: ok={pel_meta.get('ok')} tps={p_tps} total={total_s}s "
                f"card={pel_meta.get('gallery_path')}",
                flush=True,
            )

    finally:
        print(f"[{cid}] Unloading & tearing down server...", flush=True)
        try:
            requests.post(f"{BASE_URL}/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(3.0)
        try:
            out = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.free,temperature.gpu,power.draw", "--format=csv,noheader"],
                text=True,
                timeout=5,
            ).strip()
            print(f"[{cid}] Post-teardown GPU: {out}", flush=True)
        except Exception:
            pass

    return rec


def main() -> int:
    champions = [
        {
            "id": "C1_Strata_Std",
            "label": "① 標準・Strata 第一（S77_C：GSQ-RCO + 1207 新 MTP・128K・省顯存散文王）",
            "short_title": "① 標準・Strata 第一 (S77_C)",
            "engine_kind": "strata0177",
            "strata_src": r"<BENCH_DATA_ROOT>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ\raw\S77_C_GSQ_1207Q2MTP_Daily_base_cfg.json",
            "html_filename": "01_標準Strata_S77C_鹈鹕测试.html",
        },
        {
            "id": "C2_Basalt_Std",
            "label": "② 標準・Basalt 第一（HB10：NVFP4 + MTP・128K・全場最高智商 90.0%）",
            "short_title": "② 標準・Basalt 第一 (HB10)",
            "engine_kind": "basalt",
            "basalt_overrides": {
                "drafter": "mtp", "spec": 8, "vram-reserve-mib": 896,
                "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85, "pool-workers": 11,
            },
            "html_filename": "02_標準Basalt_HB10_鹈鹕测试.html",
        },
        {
            "id": "C3_Strata_Ext",
            "label": "③ 極限・Strata 第一（HB11：GSQ-RCO + DFlash2 c0.50・128K・零超時均速總王 134.8 t/s）",
            "short_title": "③ 極限・Strata 第一 (HB11)",
            "engine_kind": "strata0177",
            "strata_src": r"<BENCH_DATA_ROOT>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ\raw\S77_E_GSQ_DFlash2_Max_base_cfg.json",
            "html_filename": "03_極限Strata_HB11_鹈鹕测试.html",
        },
        {
            "id": "C4_Basalt_Ext",
            "label": "④ 極限・Basalt 第一（HB9：NVFP4 + DFlash2・128K・峰值 189.3 / 讀題 5948）",
            "short_title": "④ 極限・Basalt 第一 (HB9)",
            "engine_kind": "basalt",
            "basalt_overrides": {
                "drafter": "dflash2", "spec": 5, "vram-reserve-mib": 1152,
                "adapt-every": 64, "adapt-swaps": 64, "adapt-decay": 0.70, "pool-workers": 11,
            },
            "html_filename": "04_極限Basalt_HB9_鹈鹕测试.html",
        },
        {
            "id": "C5_Context_1M",
            "label": "⑤ 超長上下文第一（L3/HB13：Strata 0.1.77 GSQ-RCO + 1207 MTP・原生 1M q4_0）",
            "short_title": "⑤ 上下文 1M 第一 (L3/HB13)",
            "engine_kind": "strata0177",
            "strata_src": r"<BENCH_DATA_ROOT>\02_Phase2_長上下文128K與512K\raw\L3_GSQ_1M_q4_launch_config.json",
            "html_filename": "05_上下文1M_L3_鹈鹕测试.html",
            "also_classic_svg": True,
        },
    ]

    summary_path = OUT_DIR / "pelican20_5champions_summary.json"
    records: list[dict] = []
    for sp in champions:
        rec = run_champion(sp)
        records.append(rec)
        # Write incremental progress after each champion
        summary_path.write_text(
            json.dumps({"records": records, "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    print(f"\nALL 5 CHAMPIONS PELICAN-20 COMPLETE -> {summary_path}", flush=True)
    for r in records:
        print(
            f"  {r['id']}: ok={r['ok']} tps={r.get('decode_tps')} elapsed={r.get('elapsed_s')}s "
            f"comp={r.get('completion_tokens')} html={r.get('html_bytes')}B ({r.get('html_lines')}L) "
            f"kw={r.get('keywords_hit')}/{r.get('keywords_total')} audio={r.get('has_web_audio')} "
            f"VRAM={r.get('peak_vram_mib')}M RAM={r.get('min_ram_avail_gib')}G "
            f"T={r.get('peak_temp_c')}C/{r.get('peak_power_w')}W",
            flush=True,
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
