#!/usr/bin/env python3
"""Studio-grade Stage 3 Rematch chart (HTML/CSS/SVG -> headless Edge PNG):
UD-IQ4_XS (4-bit) vs UD-IQ3_XXS (3-bit) @ 128K + --adapt-async 1 Iron Law Proof."""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chart_gen import render_html_to_png

OUT1 = Path(r"<BENCH_DATA_ROOT>\04_Phase4_ISTA_GSQ-RCO_IQ3\charts\stage3_rematch_iq3_vs_iq4_128k.png")
OUT2 = Path(r"<BENCH_DATA_ROOT>\03_Phase3_UD-IQ4_XS黃金4bit\charts\stage3_rematch_iq3_vs_iq4_128k.png")

ROWS = [
    ("S2A", "IQ4 日常開網頁", "讀 SSD 50.5G", 41.4, 44.7, 911, "5.16G*", "67°C / 92W", "iq4_bad"),
    ("S3R1", "IQ4 標準 (Overlap)", "舊變數卡住", 51.7, 53.7, 903, "0.52G", "68°C / 97W", "iq4_mid"),
    ("S2C", "IQ4 純淨 (1024/async)", "OS 快取 0 讀盤", 57.3, 63.9, 924, "0.48G", "69°C / 93W", "iq4_ok"),
    ("S3R2B", "IQ4 極限 (無 async)", "640/12.5G", 62.0, 62.3, 1303, "1.91G", "69°C / 94W", "iq4_ok"),
    ("S3R2C ★", "IQ4 極限封頂 (async)", "640/12.5G/async", 64.7, 68.0, 1343, "0.16–1.71G", "70°C / 104W", "iq4_win"),
    ("S3R3", "IQ3 日常 (無 async)", "關 async 暴跌!", 63.3, 57.0, 1035, "7.62G", "72°C / 107W", "iq3_bad"),
    ("S1_128K ★", "IQ3 日常多工主力", "1024/12G/async", 73.6, 69.4, 1062, "6.46G", "74°C / 103W", "iq3_ok"),
    ("S3R4 ★", "IQ3 極限封頂 (async)", "640/12G/async", 76.9, 71.7, 1512, "7.20G", "75°C / 105W", "iq3_win"),
]

PREFILL = [
    ("P0 基線\n(IQ3 64K / 0.1.74)", 1773.0, "#64748b"),
    ("P1A 純升級\n(IQ3 64K / 0.1.75.1)", 1964.2, "#38bdf8"),
    ("S3R4 極限\n(IQ3 128K / 1,512 槽)", 1977.8, "#22c55e"),
    ("S2A 標準\n(IQ4 128K / 911 槽)", 2053.3, "#f59e0b"),
    ("S3R2 極限 ★\n(IQ4 128K / 1,248 槽)", 2159.9, "#ef4444"),
]

RAM_BARS = [
    ("IQ4 極限滿測 (S3R2)", 0.16, "#ef4444", "僅留 0.16G (滿載)"),
    ("IQ4 純淨舊版 (S2C)", 0.48, "#f97316", "僅留 0.48G"),
    ("IQ4 極限速測 (S3R2C)", 1.71, "#f59e0b", "留 1.71G (限純淨)"),
    ("IQ3 日常主力 (S1_128K) ★", 6.46, "#10b981", "穩留 6.46G (開多網頁無憂)"),
    ("IQ3 極限滿測 (S3R4) ★", 7.20, "#22c55e", "穩留 7.20G (0 檔讀盤!)"),
]

COLOR_MAP = {
    "iq4_bad": ("#64748b", "#475569"),
    "iq4_mid": ("#94a3b8", "#64748b"),
    "iq4_ok": ("#0ea5e9", "#0284c7"),
    "iq4_win": ("#f59e0b", "#fbbf24"),
    "iq3_bad": ("#64748b", "#475569"),
    "iq3_ok": ("#10b981", "#34d399"),
    "iq3_win": ("#22c55e", "#4ade80"),
}


def build_decode_svg() -> str:
    W, H = 1480, 390
    pad_l, pad_r, pad_t, pad_b = 56, 20, 44, 108
    cw = W - pad_l - pad_r
    ch = H - pad_t - pad_b
    max_y = 90.0
    n = len(ROWS)
    step = cw / n
    bw = 44

    parts = [f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg">']
    for tick in (0, 20, 40, 60, 80):
        y = pad_t + ch - (tick / max_y) * ch
        parts.append(f'<line x1="{pad_l}" y1="{y:.1f}" x2="{W-pad_r}" y2="{y:.1f}" stroke="#334155" stroke-dasharray="4 4" stroke-width="1"/>')
        parts.append(f'<text x="{pad_l-10}" y="{y+4:.1f}" text-anchor="end" fill="#94a3b8" font-size="13">{tick}</text>')

    # Group separator between IQ4 (0..4) and IQ3 (5..7)
    sep_x = pad_l + 5 * step
    parts.append(f'<line x1="{sep_x:.1f}" y1="{pad_t-16}" x2="{sep_x:.1f}" y2="{H-12}" stroke="#f43f5e" stroke-dasharray="6 5" stroke-width="2" opacity="0.8"/>')
    parts.append(f'<text x="{pad_l + 2.5*step:.1f}" y="22" text-anchor="middle" fill="#fbbf24" font-size="15" font-weight="700">◀ Unsloth UD-IQ4_XS (4-bit｜專家 16.25 GiB) ▶</text>')
    parts.append(f'<text x="{pad_l + 6.5*step:.1f}" y="22" text-anchor="middle" fill="#4ade80" font-size="15" font-weight="700">◀ Unsloth UD-IQ3_XXS (3-bit｜專家 13.20 GiB) ▶</text>')

    for idx, (rid, lbl, sub, c_tps, p_tps, slots, ram_s, temp_s, style) in enumerate(ROWS):
        cx = pad_l + (idx + 0.5) * step
        c1, c2 = COLOR_MAP[style]
        h1 = (c_tps / max_y) * ch
        h2 = (p_tps / max_y) * ch
        y1 = pad_t + ch - h1
        y2 = pad_t + ch - h2
        x1 = cx - bw - 3
        x2 = cx + 3

        parts.append(f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{bw}" height="{h1:.1f}" rx="5" fill="{c1}"/>')
        parts.append(f'<rect x="{x2:.1f}" y="{y2:.1f}" width="{bw}" height="{h2:.1f}" rx="5" fill="{c2}" opacity="0.92"/>')
        parts.append(f'<text x="{x1+bw/2:.1f}" y="{y1-6:.1f}" text-anchor="middle" fill="#f8fafc" font-size="13.5" font-weight="700">{c_tps:.1f}</text>')
        parts.append(f'<text x="{x2+bw/2:.1f}" y="{y2-6:.1f}" text-anchor="middle" fill="#cbd5e1" font-size="13" font-weight="600">{p_tps:.1f}</text>')

        # Temperature badge inside bar base
        parts.append(f'<rect x="{cx-46:.1f}" y="{pad_t+ch-24:.1f}" width="92" height="19" rx="4" fill="#0f172a" opacity="0.82"/>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t+ch-10.5:.1f}" text-anchor="middle" fill="#e2e8f0" font-size="11">{temp_s}</text>')

        # X labels
        title_col = "#fbbf24" if style == "iq4_win" else ("#4ade80" if style in ("iq3_ok", "iq3_win") else "#e2e8f0")
        parts.append(f'<text x="{cx:.1f}" y="{pad_t+ch+22:.1f}" text-anchor="middle" fill="{title_col}" font-size="13.5" font-weight="700">{rid}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t+ch+40:.1f}" text-anchor="middle" fill="#cbd5e1" font-size="12">{lbl}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{pad_t+ch+57:.1f}" text-anchor="middle" fill="#94a3b8" font-size="11.5">{slots} 槽｜{sub}</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def build_prefill_html() -> str:
    rows_html = []
    max_v = 2300.0
    for lbl, val, col in PREFILL:
        pct = min(100.0, val / max_v * 100.0)
        lbl_html = lbl.replace("\n", " <span style='color:#94a3b8;font-weight:400'>") + "</span>"
        rows_html.append(f"""
        <div class="hbar-row">
          <div class="hbar-lbl">{lbl_html}</div>
          <div class="hbar-track">
            <div class="hbar-fill" style="width:{pct:.1f}%;background:{col};"></div>
            <span class="hbar-val">{val:,.1f} tok/s</span>
          </div>
        </div>""")
    return "\n".join(rows_html)


def build_ram_html() -> str:
    rows_html = []
    max_v = 8.5
    safe_pct = 4.0 / max_v * 100.0
    for lbl, val, col, note in RAM_BARS:
        pct = max(3.0, min(100.0, val / max_v * 100.0))
        rows_html.append(f"""
        <div class="hbar-row">
          <div class="hbar-lbl">{lbl}</div>
          <div class="hbar-track">
            <div class="safe-line" style="left:{safe_pct:.1f}%;"></div>
            <div class="hbar-fill" style="width:{pct:.1f}%;background:{col};"></div>
            <span class="hbar-val">{note}</span>
          </div>
        </div>""")
    return "\n".join(rows_html)


HTML = f"""<!doctype html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8"/>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1600px; height: 1040px;
    background: linear-gradient(145deg, #0b1120 0%, #0f172a 55%, #111827 100%);
    font-family: "Microsoft YaHei", "PingFang TC", "Noto Sans CJK TC", sans-serif;
    color: #f8fafc;
    padding: 24px 34px;
    display: flex; flex-direction: column; gap: 14px;
  }}
  .header {{
    display: flex; justify-content: space-between; align-items: flex-end;
    border-bottom: 1px solid #334155; padding-bottom: 14px;
  }}
  .h-title {{ font-size: 27px; font-weight: 800; letter-spacing: 0.3px; color: #f8fafc; }}
  .h-sub {{ font-size: 14.5px; color: #94a3b8; margin-top: 5px; }}
  .badge-row {{ display: flex; gap: 10px; }}
  .badge {{
    padding: 6px 12px; border-radius: 999px; font-size: 13px; font-weight: 700;
    background: #1e293b; border: 1px solid #334155; color: #e2e8f0;
  }}
  .badge.gold {{ border-color: #f59e0b; color: #fbbf24; background: rgba(245,158,11,0.12); }}
  .badge.green {{ border-color: #22c55e; color: #4ade80; background: rgba(34,197,94,0.12); }}

  .card {{
    background: rgba(30, 41, 59, 0.78);
    border: 1px solid #334155;
    border-radius: 14px;
    padding: 16px 22px;
  }}
  .card-hd {{
    display: flex; justify-content: space-between; align-items: center;
    margin-bottom: 8px;
  }}
  .card-title {{ font-size: 16.5px; font-weight: 700; color: #f8fafc; white-space: nowrap; }}
  .legend {{ display: flex; gap: 14px; font-size: 12.5px; color: #cbd5e1; white-space: nowrap; }}
  .lg-dot {{ display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }}

  .bottom-grid {{
    display: grid; grid-template-columns: 1.02fr 1fr; gap: 18px; flex: 1;
  }}
  .hbar-list {{ display: flex; flex-direction: column; gap: 8px; margin-top: 8px; }}
  .hbar-row {{ display: flex; flex-direction: column; gap: 4px; }}
  .hbar-lbl {{ font-size: 13.5px; font-weight: 700; color: #e2e8f0; }}
  .hbar-track {{
    position: relative; height: 24px; background: #0f172a;
    border-radius: 6px; overflow: hidden; border: 1px solid #1e293b;
  }}
  .hbar-fill {{ height: 100%; border-radius: 5px; }}
  .hbar-val {{
    position: absolute; right: 10px; top: 3px;
    font-size: 13px; font-weight: 700; color: #f8fafc;
    text-shadow: 0 1px 3px rgba(0,0,0,0.85);
  }}
  .safe-line {{
    position: absolute; top: 0; bottom: 0; width: 2px;
    background: #38bdf8; z-index: 3; opacity: 0.9;
  }}
  .footer-bar {{
    background: linear-gradient(90deg, rgba(16,185,129,0.16), rgba(245,158,11,0.16));
    border: 1px solid #475569; border-radius: 10px; padding: 11px 18px;
    font-size: 14px; color: #e2e8f0; display: flex; justify-content: space-between;
  }}
  .footer-bar b {{ color: #fde047; }}
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="h-title">階段 3 補測收官｜Strata 0.1.75.1 128K 終極雙軌對決：UD-IQ4_XS vs UD-IQ3_XXS</div>
      <div class="h-sub">RTX 5060 Laptop 8GB + i7-13700HX (w6) + 32GB DDR5｜全程掛載 Q2_0 MTP (328 MiB) + int8 KV (res 20K)｜全組智力 100/100 滿分</div>
    </div>
    <div class="badge-row">
      <div class="badge green">日常多工王：IQ3 73.6 / 76.9 t/s</div>
      <div class="badge gold">純淨讀題王：IQ4 2,159.9 t/s</div>
    </div>
  </div>

  <div class="card">
    <div class="card-hd">
      <div class="card-title">① 128K Decode 全對照｜Resident RAM 模式必開 --adapt-async 1（關掉暴跌 10+ t/s）</div>
      <div class="legend">
        <span><i class="lg-dot" style="background:#22c55e;"></i>左柱：程式碼 (t/s)</span>
        <span><i class="lg-dot" style="background:#4ade80;"></i>右柱：中文寫作 (t/s)</span>
        <span><i class="lg-dot" style="background:#0f172a;border:1px solid #94a3b8;"></i>底標：GPU 溫控/功耗</span>
      </div>
    </div>
    {build_decode_svg()}
  </div>

  <div class="bottom-grid">
    <div class="card">
      <div class="card-hd">
        <div class="card-title">② 16K 長文讀題 (Prefill)：IQ4 憑 40/40 融合算子破 2,159 新高</div>
      </div>
      <div class="hbar-list">
        {build_prefill_html()}
      </div>
    </div>

    <div class="card">
      <div class="card-hd">
        <div class="card-title">③ 32G 系統剩餘可用 RAM（藍線 = 日常多工 4.0 GiB 安全線）</div>
      </div>
      <div class="hbar-list">
        {build_ram_html()}
      </div>
    </div>
  </div>

  <div class="footer-bar">
    <span>🏆 <b>Strata 日常多工（模式 1）定案</b>：UD-IQ3_XXS @ 128K（73.6/69.4 t/s｜留 6.5G RAM｜0 讀盤）</span>
    <span>🔥 <b>Strata 純淨極限（模式 2）雙軌定案</b>：極速選 IQ3（76.9/71.7 t/s）｜4-bit 精修選 IQ4（64.7/68.0 t/s＋2,160 讀題＋涼 5°C）</span>
  </div>
</body>
</html>
"""

render_html_to_png(HTML, OUT1, width=1600, height=1040)
shutil.copy2(OUT1, OUT2)
print("Rendered:", OUT1, "and", OUT2)
