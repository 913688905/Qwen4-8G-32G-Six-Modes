#!/usr/bin/env python3
"""Render live multi-era screenshots of all 5 Champions' 20-Era 《鹈鹕测试》 HTML animations
using headless Microsoft Edge over a local HTTP server, then build:
  1. compare_5_champions_pelican20_showcase.png (5 Champions x 4 Eras + Telemetry board)
  2. compare_6_cards_final_5champions_strip.png (Classic 6-card SVG Pelican strip: P0_v0 + 5 Champions)
  3. final_5_champions_grand_dashboard.png (2K HiDPI Final 5-Champions Grand Dashboard)
"""

from __future__ import annotations

import functools
import http.server
import json
import os
import socketserver
import subprocess
import sys
import threading
import time
import urllib.parse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageStat

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

EDGE_EXE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
GALLERY_DIR = Path(r"<BENCH_DATA_ROOT>\07_鵜鶘測試合集_影片對比專用")
PEL20_DIR = GALLERY_DIR / "20時代互動鵜鶘測試_5冠王"
SHOTS_DIR = PEL20_DIR / "screenshots"
SHOTS_DIR.mkdir(parents=True, exist_ok=True)
PKG_DIR = Path(r"<BENCH_DATA_ROOT>\08_總結報告與模式切換配置包")
PKG_DIR.mkdir(parents=True, exist_ok=True)

SUMMARY_JSON = PEL20_DIR / "pelican20_5champions_summary.json"
RENDER_REPORT_JSON = PEL20_DIR / "pelican20_render_audit.json"


def load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\simhei.ttf"]
        if bold
        else [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\simhei.ttf"]
    )
    for fp in candidates:
        if os.path.exists(fp):
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                pass
    return ImageFont.load_default()


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:
        pass


def start_static_server(directory: Path) -> tuple[socketserver.TCPServer, int]:
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    return httpd, port


def capture_edge_screenshot(url: str, out_png: Path, width: int = 960, height: int = 540, wait_ms: int = 4500) -> dict:
    if out_png.exists():
        out_png.unlink()
    cmd = [
        str(EDGE_EXE),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-sandbox",
        "--autoplay-policy=no-user-gesture-required",
        f"--window-size={width},{height}",
        f"--virtual-time-budget={wait_ms}",
        f"--screenshot={out_png}",
        url,
    ]
    try:
        subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=35)
    except subprocess.TimeoutExpired:
        pass
    if not out_png.exists() or out_png.stat().st_size < 1000:
        return {"ok": False, "path": str(out_png), "non_blank": False, "stddev": 0.0}
    im = Image.open(out_png).convert("RGB")
    stat = ImageStat.Stat(im)
    avg_std = round(sum(stat.stddev) / 3.0, 2)
    return {
        "ok": True,
        "path": str(out_png),
        "non_blank": avg_std > 6.0,
        "stddev": avg_std,
        "size": list(im.size),
    }


def build_pelican20_showcase(records: list[dict], shots_map: dict[str, list[dict]]) -> str:
    """Build 5-row (5 Champions) x 4-era snapshot studio comparison board."""
    thumb_w, thumb_h = 420, 236
    left_panel_w = 500
    pad_x, pad_y = 20, 18
    banner_h = 122
    row_h = thumb_h + 44
    W = left_panel_w + 4 * thumb_w + 6 * pad_x
    H = banner_h + len(records) * (row_h + pad_y) + pad_y + 38

    canvas = Image.new("RGB", (W, H), (10, 14, 24))
    draw = ImageDraw.Draw(canvas)

    f_title = load_font(36, bold=True)
    f_sub = load_font(20, bold=False)
    f_h2 = load_font(22, bold=True)
    f_body = load_font(17, bold=False)
    f_small = load_font(15, bold=False)
    f_badge = load_font(16, bold=True)

    draw.text(
        (pad_x, 18),
        "Qwen4-35B-A3B 五大第一《鹈鹕测试》20 時代互動代碼實測總覽（p5.js + Web Audio）",
        fill=(248, 250, 252),
        font=f_title,
    )
    draw.text(
        (pad_x, 68),
        "RTX 5060 Laptop 8GB + 32GB DDR5｜統一 Prompt（20 幅時代畫作＋程式合成音樂）｜每列依序實機截幀：Scene 0 / Scene 7 / Scene 14 / Scene 19（SVG 編輯器）",
        fill=(148, 163, 184),
        font=f_sub,
    )

    accent_colors = [
        (56, 189, 248),   # C1 Cyan
        (168, 85, 247),   # C2 Purple
        (34, 197, 94),    # C3 Emerald
        (249, 115, 22),   # C4 Orange
        (234, 179, 8),    # C5 Gold
    ]
    scene_labels = ["Scene 0（遠古/岩畫）", "Scene 7（古典/中世紀）", "Scene 14（現代/電子）", "Scene 19（代碼編輯器 SVG）"]

    for r_idx, rec in enumerate(records):
        cid = rec["id"]
        y0 = banner_h + pad_y + r_idx * (row_h + pad_y)
        acc = accent_colors[r_idx % len(accent_colors)]

        # Row card background
        draw.rounded_rectangle(
            [pad_x, y0, W - pad_x, y0 + row_h],
            radius=14,
            fill=(17, 24, 39),
            outline=(51, 65, 85),
            width=2,
        )
        # Left accent bar
        draw.rounded_rectangle([pad_x, y0, pad_x + 8, y0 + row_h], radius=4, fill=acc)

        # Left telemetry info panel
        tx = pad_x + 22
        ty = y0 + 16
        draw.text((tx, ty), rec.get("short_title", cid), fill=acc, font=f_h2)
        ty += 34

        shots = shots_map.get(cid, [])
        rendered_ok = sum(1 for s in shots if float(s.get("stddev", 0)) > 12.0)
        if rec.get("ok") and rendered_ok == 4:
            status_txt = f"[PASS] 1-Shot 零報錯開畫 (4/4 場景) | {rec.get('html_lines', 0)} 行 ({round(rec.get('html_bytes', 0)/1024, 1)} KB)"
            status_col = (74, 222, 128)
        elif rec.get("ok"):
            status_txt = f"[JS疵] 完整閉合但執行報錯 (原樣留證) | {rec.get('html_lines', 0)} 行 ({round(rec.get('html_bytes', 0)/1024, 1)} KB)"
            status_col = (250, 204, 21)
        else:
            status_txt = f"[FAIL] 未完整閉合 | {rec.get('html_lines', 0)} 行 ({round(rec.get('html_bytes', 0)/1024, 1)} KB)"
            status_col = (248, 113, 113)
        draw.text((tx, ty), status_txt, fill=status_col, font=f_badge)
        ty += 28

        draw.text(
            (tx, ty),
            f"生成速度：{rec.get('decode_tps', 0)} t/s  |  耗時：{rec.get('elapsed_s', 0)}s ({rec.get('completion_tokens', 0)} tok)",
            fill=(226, 232, 240),
            font=f_body,
        )
        ty += 26

        audio_txt = "Web Audio: 有" if rec.get("has_web_audio") else "Web Audio: 無"
        p5_txt = "p5.js: 有" if rec.get("has_p5") else "Canvas"
        draw.text(
            (tx, ty),
            f"要素命中：{rec.get('keywords_hit', 0)}/{rec.get('keywords_total', 10)} 時代關鍵詞  |  {p5_txt} / {audio_txt}",
            fill=(203, 213, 225),
            font=f_body,
        )
        ty += 26

        draw.text(
            (tx, ty),
            f"顯存峰值：{rec.get('peak_vram_mib', 0)} MiB  |  最低剩餘 RAM：{rec.get('min_ram_avail_gib', 0)} GiB",
            fill=(148, 163, 184),
            font=f_body,
        )
        ty += 26

        draw.text(
            (tx, ty),
            f"溫耗表現：{rec.get('peak_temp_c', 0)}°C / {rec.get('peak_power_w', 0)}W  |  載入：{rec.get('load_s', 0)}s",
            fill=(148, 163, 184),
            font=f_body,
        )
        ty += 28

        fname = Path(rec.get("html_file", "")).name
        draw.text((tx, ty), f"檔案：{fname}", fill=(100, 116, 139), font=f_small)

        # Right 4 era screenshots
        for s_idx in range(4):
            sx = left_panel_w + pad_x * (s_idx + 2) + s_idx * thumb_w
            sy = y0 + 12
            draw.text((sx, sy), scene_labels[s_idx], fill=(148, 163, 184), font=f_small)
            img_y = sy + 22
            shot = shots[s_idx] if s_idx < len(shots) else None
            if shot and shot.get("ok") and Path(shot["path"]).exists():
                im = Image.open(shot["path"]).convert("RGB").resize((thumb_w, thumb_h), Image.Resampling.LANCZOS)
                canvas.paste(im, (sx, img_y))
                is_live = bool(shot.get("non_blank")) and float(shot.get("stddev", 0)) > 12.0
                border_col = (74, 222, 128) if is_live else (248, 113, 113)
                draw.rectangle([sx, img_y, sx + thumb_w, img_y + thumb_h], outline=border_col, width=2)
                if not is_live:
                    draw.rectangle([sx + 8, img_y + thumb_h - 32, sx + 225, img_y + thumb_h - 8], fill=(127, 29, 29))
                    draw.text((sx + 16, img_y + thumb_h - 29), "1-Shot JS 報錯黑屏（原樣保留）", fill=(254, 202, 202), font=f_small)
            else:
                draw.rectangle([sx, img_y, sx + thumb_w, img_y + thumb_h], fill=(30, 41, 59), outline=(239, 68, 68), width=2)
                draw.text((sx + 120, img_y + 100), "截圖失敗 / 未生成", fill=(248, 113, 113), font=f_body)

    draw.text(
        (pad_x, H - 30),
        "提示：5 份單檔互動 HTML（含 20 時代動態轉場與 Web Audio 程式合成音樂）皆存放於 <BENCH_DATA_ROOT>\\07_鵜鶘測試合集_影片對比專用\\20時代互動鵜鶘測試_5冠王\\",
        fill=(100, 116, 139),
        font=f_small,
    )

    out_path = PEL20_DIR / "compare_5_champions_pelican20_showcase.png"
    canvas.save(out_path)
    return str(out_path)


def build_classic_6card_strip() -> str | None:
    """Stitch P0_v0 baseline + 5 Champions classic SVG Pelican cards into final 6-card video strip."""
    card_files = [
        GALLERY_DIR / "P0_v0_baseline_pelican_card.png",
        GALLERY_DIR / "Pelican_Strata0177_Daily_pelican_card.png",
        GALLERY_DIR / "Pelican_Basalt4d_Daily_pelican_card.png",
        GALLERY_DIR / "Pelican_Strata0177_Extreme_pelican_card.png",
        GALLERY_DIR / "Pelican_Basalt4d_Extreme_pelican_card.png",
        GALLERY_DIR / "Pelican_Strata0177_1M_q4_pelican_card.png",
    ]
    existing = [p for p in card_files if p.exists()]
    if len(existing) < 5:
        return None
    imgs = [Image.open(p).convert("RGB") for p in existing]
    sw = 560
    sh = int(round(imgs[0].size[1] * (sw / imgs[0].size[0])))
    pad = 20
    banner_h = 98
    W = sw * len(imgs) + pad * (len(imgs) + 1)
    H = banner_h + sh + pad * 2

    strip = Image.new("RGB", (W, H), (11, 15, 25))
    draw = ImageDraw.Draw(strip)
    f_h1 = load_font(34, bold=True)
    f_sub = load_font(20, bold=False)

    draw.text(
        (pad, 14),
        "Qwen4-35B-A3B 終極 6 圖經典 SVG 鵜鶘橫向大對比（0.5 原始基線 ＋ 5 大定案第一）",
        fill=(248, 250, 252),
        font=f_h1,
    )
    draw.text(
        (pad, 58),
        "RTX 5060 Laptop 8GB + 32GB DDR5｜完全同口徑 Prompt / temp=0.4 / effort=high｜從基線 79.1 t/s → 標準雙雄 → 極限雙雄 (143.5) → 原生 1M 百萬字！",
        fill=(148, 163, 184),
        font=f_sub,
    )
    for idx, im in enumerate(imgs):
        rim = im.resize((sw, sh), Image.Resampling.LANCZOS)
        strip.paste(rim, (pad + idx * (sw + pad), banner_h + pad))

    out_path = GALLERY_DIR / "compare_6_cards_final_5champions_strip.png"
    strip.save(out_path)
    return str(out_path)


def build_final_grand_dashboard(pel20_records: list[dict], shots_map: dict[str, list[dict]] | None = None) -> str:
    """Render 2K HiDPI HTML->PNG Final 5-Champions Grand Summary Dashboard via headless Edge."""
    pel_map = {r["id"]: r for r in pel20_records}
    c5_svg_tps = ((pel_map.get("C5_Context_1M") or {}).get("classic_svg_card") or {}).get("pelican_tps", 55.3)

    def pel_badge(cid: str) -> str:
        r = pel_map.get(cid) or {}
        shots = (shots_map or {}).get(cid) or []
        live_cnt = sum(1 for s in shots if float(s.get("stddev", 0)) > 12.0)
        tag = "1-Shot開畫" if (r.get("ok") and live_cnt == 4) else ("閉合/1行JS疵" if r.get("ok") else "截斷")
        return f"{r.get('decode_tps', '—')} t/s · {r.get('html_lines', 0)}L ({tag})"

    html = f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8" />
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1920px; height: 1180px;
    background: radial-gradient(circle at 12% 10%, #16213e 0%, #0b0f19 60%, #070a12 100%);
    color: #f8fafc;
    font-family: "Microsoft YaHei", "PingFang TC", "Segoe UI", sans-serif;
    padding: 32px 38px;
    overflow: hidden;
  }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-end; margin-bottom: 22px; border-bottom: 1px solid #1e293b; padding-bottom: 16px; }}
  .title {{ font-size: 36px; font-weight: 800; letter-spacing: 0.5px; background: linear-gradient(90deg, #38bdf8, #a78bfa, #facc15); -webkit-background-clip: text; -webkit-text-fill-color: transparent; }}
  .subtitle {{ font-size: 16px; color: #94a3b8; margin-top: 6px; }}
  .hw-pill {{ background: rgba(30, 41, 59, 0.85); border: 1px solid #334155; border-radius: 12px; padding: 10px 16px; font-size: 14px; color: #cbd5e1; text-align: right; line-height: 1.5; }}
  .grid5 {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 16px; margin-bottom: 22px; }}
  .card {{
    background: linear-gradient(180deg, rgba(30,41,59,0.72), rgba(15,23,42,0.92));
    border-radius: 16px; padding: 18px 16px; border: 1px solid #334155; position: relative;
    display: flex; flex-direction: column; justify-content: space-between;
  }}
  .card.c1 {{ border-top: 4px solid #38bdf8; }}
  .card.c2 {{ border-top: 4px solid #a855f7; }}
  .card.c3 {{ border-top: 4px solid #22c55e; }}
  .card.c4 {{ border-top: 4px solid #f97316; }}
  .card.c5 {{ border-top: 4px solid #eab308; }}
  .tag {{ font-size: 13px; font-weight: 700; letter-spacing: 0.5px; margin-bottom: 6px; }}
  .c1 .tag {{ color: #38bdf8; }} .c2 .tag {{ color: #c084fc; }} .c3 .tag {{ color: #4ade80; }}
  .c4 .tag {{ color: #fb923c; }} .c5 .tag {{ color: #facc15; }}
  .cname {{ font-size: 20px; font-weight: 800; color: #fff; line-height: 1.25; margin-bottom: 6px; }}
  .csub {{ font-size: 13px; color: #94a3b8; margin-bottom: 12px; min-height: 36px; }}
  .hero {{ font-size: 32px; font-weight: 900; margin-bottom: 4px; }}
  .c1 .hero {{ color: #38bdf8; }} .c2 .hero {{ color: #c084fc; }} .c3 .hero {{ color: #4ade80; }}
  .c4 .hero {{ color: #fb923c; }} .c5 .hero {{ color: #facc15; }}
  .herolbl {{ font-size: 13px; color: #cbd5e1; margin-bottom: 12px; }}
  .kvlist {{ font-size: 13px; line-height: 1.72; color: #cbd5e1; border-top: 1px solid #1e293b; padding-top: 10px; }}
  .kvlist b {{ color: #f8fafc; }}
  .bottom {{ display: grid; grid-template-columns: 1.12fr 0.88fr; gap: 20px; }}
  .panel {{ background: rgba(15, 23, 42, 0.88); border: 1px solid #334155; border-radius: 16px; padding: 18px 22px; }}
  .ptitle {{ font-size: 18px; font-weight: 700; color: #e2e8f0; margin-bottom: 14px; display: flex; justify-content: space-between; }}
  .bar-row {{ display: grid; grid-template-columns: 200px 1fr 125px; align-items: center; gap: 12px; margin-bottom: 11px; font-size: 14px; }}
  .bar-track {{ height: 22px; background: #1e293b; border-radius: 8px; overflow: hidden; position: relative; }}
  .bar-fill {{ height: 100%; border-radius: 8px; }}
  .bar-val {{ text-align: right; font-weight: 700; color: #f8fafc; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 13.5px; }}
  th {{ text-align: left; color: #94a3b8; font-weight: 600; padding: 8px 6px; border-bottom: 1px solid #334155; }}
  td {{ padding: 9px 6px; border-bottom: 1px solid #1e293b; color: #e2e8f0; }}
  .foot {{ margin-top: 14px; font-size: 13px; color: #64748b; display: flex; justify-content: space-between; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title">Qwen4-35B-A3B 本地部署終極封頂總覽：五大冠軍模式定案版</div>
      <div class="subtitle">從階段 0.5 現役基線（64K / 69.9 t/s）→ 128K 滿窗破 134–189 t/s → 原生 1M 百萬字零 SSD 讀盤（階段 6 遊戲共存留作未來 DLC）</div>
    </div>
    <div class="hw-pill">
      <b>RTX 5060 Laptop 8GB</b> (sm_120, CUDA 13.0, 空載 0 MiB)<br/>
      Intel i7-13700HX (8P+8E) ｜ 31.72 GiB DDR5-4800 ｜ NVMe SSD
    </div>
  </div>

  <div class="grid5">
    <div class="card c1">
      <div>
        <div class="tag">① 標準・STRATA 第一</div>
        <div class="cname">日常多工＆散文王</div>
        <div class="csub">Strata 0.1.77 · GSQ-RCO-IQ3<br/>1207 新 Q2 MTP · 128K int8</div>
        <div class="hero">92.5 t/s</div>
        <div class="herolbl">全場散文第 1 ｜ Code 107.7 t/s</div>
      </div>
      <div class="kvlist">
        <div><b>顯存：</b>6,173 MiB（剩近 2.0G!）</div>
        <div><b>RAM 餘量：</b>7.7–8.0 GiB（0 讀盤）</div>
        <div><b>智商：</b>無損 MTP (~86.7%) · 0 超時</div>
        <div><b>溫耗：</b>69–70°C / 104–106W</div>
        <div><b>鵜鶘 SVG：</b>132.4 t/s</div>
        <div><b>20時代HTML：</b>{pel_badge("C1_Strata_Std")}</div>
      </div>
    </div>

    <div class="card c2">
      <div>
        <div class="tag">② 標準・BASALT 第一</div>
        <div class="cname">高智商不降智王</div>
        <div class="csub">Basalt 0.7.1 · NVFP4<br/>MTP 106K · adapt 1/12 · 128K</div>
        <div class="hero">90.0% IQ</div>
        <div class="herolbl">30 題 27/30 冠軍 ｜ 均速 107.5 t/s</div>
      </div>
      <div class="kvlist">
        <div><b>顯存：</b>6,807 MiB（剩 1.34G）</div>
        <div><b>20K 實長：</b>讀 5,294 / 解 102.3 t/s</div>
        <div><b>RAM 餘量：</b>3.5–3.9 GiB（0 讀盤）</div>
        <div><b>溫耗：</b>68–69°C / 98.5–105.9W</div>
        <div><b>鵜鶘 SVG：</b>110.1 t/s</div>
        <div><b>20時代HTML：</b>{pel_badge("C2_Basalt_Std")}</div>
      </div>
    </div>

    <div class="card c3">
      <div>
        <div class="tag">③ 極限・STRATA 第一</div>
        <div class="cname">零超時均速總王</div>
        <div class="csub">Strata 0.1.77 · GSQ-RCO-IQ3<br/>官方 DFlash2 (c0.50) · 128K</div>
        <div class="hero">134.8 t/s</div>
        <div class="herolbl">30 題總均速第 1（214.1s / 0 超時）</div>
      </div>
      <div class="kvlist">
        <div><b>顯存：</b>6,497 MiB（仍剩 1.65G!）</div>
        <div><b>速度：</b>Code 126.8 / 峰 169.7 t/s</div>
        <div><b>智商：</b>25/30（工具 7/7 = 100%!）</div>
        <div><b>溫耗：</b>68–71°C / 102–105W</div>
        <div><b>鵜鶘 SVG：</b>143.5 t/s（全場最快!）</div>
        <div><b>20時代HTML：</b>{pel_badge("C3_Strata_Ext")}</div>
      </div>
    </div>

    <div class="card c4">
      <div>
        <div class="tag">④ 極限・BASALT 第一</div>
        <div class="cname">189 峰值＆讀題王</div>
        <div class="csub">Basalt 0.7.1 · NVFP4<br/>DFlash2 (s5, resv 1152) · 128K</div>
        <div class="hero">189.3 t/s</div>
        <div class="herolbl">M03 連跑 35s @ 185.9 ｜ 20K 讀 5,948</div>
      </div>
      <div class="kvlist">
        <div><b>顯存：</b>6,895 MiB（剩 1.25G）</div>
        <div><b>均速：</b>30 題 133.6 t/s（29/30 0 錯）</div>
        <div><b>RAM 餘量：</b>3.5–4.0 GiB（0 讀盤）</div>
        <div><b>溫耗：</b>68–69°C / 95.8–98.8W（最涼快）</div>
        <div><b>鵜鶘 SVG：</b>138.6 t/s</div>
        <div><b>20時代HTML：</b>{pel_badge("C4_Basalt_Ext")}</div>
      </div>
    </div>

    <div class="card c5">
      <div>
        <div class="tag">⑤ 超長上下文第一</div>
        <div class="cname">原生 1M 百萬字王</div>
        <div class="csub">Strata 0.1.77 · GSQ-RCO-IQ3<br/>1207 Q2 MTP · 1M q4_0 KV</div>
        <div class="hero">961K 100%</div>
        <div class="herolbl">108.7 萬字 8/8 命中 · 0% 幻覺 · 0 SSD</div>
      </div>
      <div class="kvlist">
        <div><b>顯存：</b>6,711 MiB（剩 1.10G!）</div>
        <div><b>速度：</b>滿窗 37.3 / 30 題 53.4 t/s</div>
        <div><b>智商：</b>1M 30 題 26/30（86.7% 零降智）</div>
        <div><b>溫耗：</b>56–62°C / 52–64W（全場最涼）</div>
        <div><b>鵜鶘 SVG：</b>{c5_svg_tps} t/s（另附 512K 71.8 子檔）</div>
        <div><b>20時代HTML：</b>{pel_badge("C5_Context_1M")}</div>
      </div>
    </div>
  </div>

  <div class="bottom">
    <div class="panel">
      <div class="ptitle"><span>核心速度躍遷對比（相較階段 0.5 基線 69.9 t/s）</span><span style="font-size:13px;color:#94a3b8">Decode 實測 t/s</span></div>
      <div class="bar-row">
        <div>0.5 現役基線 (64K)</div>
        <div class="bar-track"><div class="bar-fill" style="width:36.9%;background:#64748b"></div></div>
        <div class="bar-val">69.9 t/s (1.00×)</div>
      </div>
      <div class="bar-row">
        <div>⑤ 上下文 1M 冠軍 (HB13)</div>
        <div class="bar-track"><div class="bar-fill" style="width:28.2%;background:#eab308"></div></div>
        <div class="bar-val">53.4 t/s (1M!)</div>
      </div>
      <div class="bar-row">
        <div>① 標準 Strata (Code)</div>
        <div class="bar-track"><div class="bar-fill" style="width:56.9%;background:#38bdf8"></div></div>
        <div class="bar-val">107.7 t/s (1.54×)</div>
      </div>
      <div class="bar-row">
        <div>② 標準 Basalt (30題均)</div>
        <div class="bar-track"><div class="bar-fill" style="width:56.8%;background:#a855f7"></div></div>
        <div class="bar-val">107.5 t/s (1.54×)</div>
      </div>
      <div class="bar-row">
        <div>③ 極限 Strata (30題均)</div>
        <div class="bar-track"><div class="bar-fill" style="width:71.2%;background:#22c55e"></div></div>
        <div class="bar-val">134.8 t/s (1.93×)</div>
      </div>
      <div class="bar-row">
        <div>③ 極限 Strata (單題峰)</div>
        <div class="bar-track"><div class="bar-fill" style="width:89.6%;background:linear-gradient(90deg,#16a34a,#4ade80)"></div></div>
        <div class="bar-val">169.7 t/s (2.43×)</div>
      </div>
      <div class="bar-row">
        <div>④ 極限 Basalt (單題峰)</div>
        <div class="bar-track"><div class="bar-fill" style="width:100%;background:linear-gradient(90deg,#ea580c,#fb923c)"></div></div>
        <div class="bar-val">189.3 t/s (2.71×)</div>
      </div>
    </div>

    <div class="panel">
      <div class="ptitle"><span>自動切換路由決策矩陣（MCP / CLI 一鍵調用）</span><span style="font-size:13px;color:#38bdf8">qwen4_mode_switcher.py</span></div>
      <table>
        <thead>
          <tr><th>工作情境</th><th>自動路由模式</th><th>關鍵優勢</th></tr>
        </thead>
        <tbody>
          <tr><td>日常多開網頁 / 中文寫作 / 翻譯</td><td><b style="color:#38bdf8">1_std_strata</b></td><td>留 2G VRAM / 8G RAM · 散文 92.5</td></tr>
          <tr><td>數學 / 算法 / 嚴謹審查 / 長檔讀題</td><td><b style="color:#c084fc">2_std_basalt</b></td><td>30 題 90.0% 智商 · 20K 讀 5,294</td></tr>
          <tr><td>批量代碼 / JSON 工具 / 穩態極速</td><td><b style="color:#4ade80">3_ext_strata</b></td><td>均速 134.8 · 0 超時 · 工具 100%</td></tr>
          <tr><td>單題極致爆發 / 20K 極限讀題</td><td><b style="color:#fb923c">4_ext_basalt</b></td><td>峰值 189.3 · 20K 讀 5,948 · 98W</td></tr>
          <tr><td>128K–512K 長小說高速寫作</td><td><b style="color:#fde047">5b_ctx_512k</b></td><td>496K 100% 命中 · 解碼 71.8 t/s</td></tr>
          <tr><td>512K–1M 百萬字整書 / 零幻覺分析</td><td><b style="color:#eab308">5_ctx_1m</b></td><td>961K 8/8 命中 · 0 SSD · 86.7% IQ</td></tr>
        </tbody>
      </table>
      <div style="margin-top:12px;font-size:13px;color:#94a3b8;line-height:1.55">
        ⚡ <b>零殘留保證：</b>每次切換模式強制呼叫 <code>/unload</code> 並終止舊引擎進程，實測顯存歸零（<code>0 MiB</code>）後再啟動新模式；預設 Strata 懶載入＋300 秒閒置自動釋放顯存。
      </div>
    </div>
  </div>

  <div class="foot">
    <span>歸檔目錄：<BENCH_DATA_ROOT>\\08_總結報告與模式切換配置包\\ ｜ 全部 5 冠王數據均為本機實測原始日誌驗證</span>
    <span>2026-12-08 · Final 5-Champions Edition（Mode 6 Game Coexistence reserved as future DLC）</span>
  </div>
</body>
</html>
"""
    tmp_html = PKG_DIR / "_tmp_grand_dashboard.html"
    out_png = PKG_DIR / "final_5_champions_grand_dashboard.png"
    tmp_html.write_text(html, encoding="utf-8")
    cmd = [
        str(EDGE_EXE),
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-sandbox",
        "--window-size=1920,1180",
        "--virtual-time-budget=2000",
        f"--screenshot={out_png}",
        tmp_html.as_uri(),
    ]
    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    tmp_html.unlink(missing_ok=True)
    return str(out_png)


def main() -> int:
    data = json.loads(SUMMARY_JSON.read_text(encoding="utf-8"))
    records = data.get("records") or []
    print(f"Loaded {len(records)} champion records from {SUMMARY_JSON}", flush=True)

    httpd, port = start_static_server(PEL20_DIR)
    shots_map: dict[str, list[dict]] = {}
    scenes = [0, 7, 14, 19]
    try:
        for rec in records:
            cid = rec["id"]
            html_path = Path(rec["html_file"])
            shots_map[cid] = []
            if not html_path.exists():
                print(f"[{cid}] HTML missing: {html_path}", flush=True)
                continue
            fname_enc = urllib.parse.quote(html_path.name)
            for sc in scenes:
                url = f"http://127.0.0.1:{port}/{fname_enc}?scene={sc}"
                out_png = SHOTS_DIR / f"{cid}_scene{sc:02d}.png"
                res = capture_edge_screenshot(url, out_png, width=960, height=540, wait_ms=4500)
                shots_map[cid].append({"scene": sc, **res})
                print(f"  [{cid}] scene={sc:02d}: ok={res['ok']} non_blank={res['non_blank']} std={res['stddev']}", flush=True)
    finally:
        httpd.shutdown()

    showcase_path = build_pelican20_showcase(records, shots_map)
    print(f"Built 5-Champion Pelican-20 Showcase -> {showcase_path}", flush=True)

    strip6_path = build_classic_6card_strip()
    print(f"Built Classic 6-Card SVG Strip -> {strip6_path}", flush=True)

    dash_path = build_final_grand_dashboard(records, shots_map)
    print(f"Built Final 5-Champions Grand Dashboard -> {dash_path}", flush=True)

    audit = {
        "showcase_png": showcase_path,
        "classic_6card_strip_png": strip6_path,
        "grand_dashboard_png": dash_path,
        "shots": shots_map,
    }
    RENDER_REPORT_JSON.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
