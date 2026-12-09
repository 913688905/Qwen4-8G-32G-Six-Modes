#!/usr/bin/env python3
"""Generate two studio-grade Chinese PNG charts via headless Edge:
1) stage3_v2_vram_boost_128k.png (Stage 3 V2 after reclaiming +526 MiB VRAM)
2) stage4_basalt_optimization_and_vs_strata.png (Stage 4 Basalt 0.7.1 NVFP4 tuning & Strata showdown)
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from chart_gen import render_html_to_png

OUT_S3_A = Path(r"<BENCH_DATA_ROOT>\04_Phase4_ISTA_GSQ-RCO_IQ3\charts\stage3_v2_vram_boost_128k.png")
OUT_S3_B = Path(r"<BENCH_DATA_ROOT>\03_Phase3_UD-IQ4_XS黃金4bit\charts\stage3_v2_vram_boost_128k.png")
OUT_S4 = Path(r"<BENCH_DATA_ROOT>\05_Phase5_Basalt071_NVFP4\charts\stage4_basalt_optimization_and_vs_strata.png")
OUT_S4.parent.mkdir(parents=True, exist_ok=True)


# =========================================================================
# CHART 1: Stage 3 V2 (+526 MiB VRAM Boost)
# =========================================================================
S3_ROWS = [
    ("S1_128K (清顯存前)", "IQ3 日常 1024", "1,062 槽", 73.6, 69.4, "74°C / 103W", "#0284c7", "#38bdf8"),
    ("S3V2_IQ3 日常 ★", "IQ3 日常 1024", "1,415 槽 (+353!)", 79.9, 74.1, "73°C / 104W", "#10b981", "#34d399"),
    ("S3R4 (清顯存前)", "IQ3 極限 640", "1,512 槽", 76.9, 71.7, "75°C / 105W", "#0284c7", "#38bdf8"),
    ("S3V2_IQ3 極限 🏆", "IQ3 極限 640", "1,706 槽 (+194!)", 81.3, 76.0, "74°C / 111W", "#22c55e", "#4ade80"),
    ("S3R2C (清顯存前)", "IQ4 極限 640", "1,343 槽 (OS快取)", 64.7, 68.0, "70°C / 104W", "#d97706", "#fbbf24"),
    ("S3V2_IQ4_640", "IQ4 極限 640", "1,458 槽 (讀SSD 13.9G)", 63.3, 62.9, "73°C / 103W", "#64748b", "#94a3b8"),
    ("S3V2_IQ4_448", "IQ4 鋼絲 448", "1,576 槽 (讀SSD 6.7G)", 64.3, 62.3, "69°C / 94W", "#64748b", "#94a3b8"),
]


def build_s3_svg() -> str:
    W, H = 1480, 390
    pl, pr, pt, pb = 54, 20, 44, 102
    cw, ch = W - pl - pr, H - pt - pb
    max_y = 92.0
    n = len(S3_ROWS)
    step = cw / n
    bw = 50
    p = [f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg">']
    for tick in (0, 20, 40, 60, 80):
        y = pt + ch - (tick / max_y) * ch
        p.append(f'<line x1="{pl}" y1="{y:.1f}" x2="{W-pr}" y2="{y:.1f}" stroke="#334155" stroke-dasharray="4 4"/>')
        p.append(f'<text x="{pl-10}" y="{y+4:.1f}" text-anchor="end" fill="#94a3b8" font-size="13">{tick}</text>')
    sep_x = pl + 4 * step
    p.append(f'<line x1="{sep_x:.1f}" y1="{pt-18}" x2="{sep_x:.1f}" y2="{H-12}" stroke="#f43f5e" stroke-dasharray="6 5" stroke-width="2" opacity="0.8"/>')
    p.append(f'<text x="{pl+2*step:.1f}" y="22" text-anchor="middle" fill="#4ade80" font-size="15" font-weight="700">◀ UD-IQ3_XXS (3-bit) 清顯存後直接破 80 tok/s！ ▶</text>')
    p.append(f'<text x="{pl+5.5*step:.1f}" y="22" text-anchor="middle" fill="#fbbf24" font-size="15" font-weight="700">◀ UD-IQ4_XS (4-bit) 仍受制 32G RAM 牆 ▶</text>')

    for idx, (rid, lbl, sub, c_tps, p_tps, temp_s, c1, c2) in enumerate(S3_ROWS):
        cx = pl + (idx + 0.5) * step
        h1, h2 = (c_tps / max_y) * ch, (p_tps / max_y) * ch
        y1, y2 = pt + ch - h1, pt + ch - h2
        x1, x2 = cx - bw - 3, cx + 3
        p.append(f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{bw}" height="{h1:.1f}" rx="5" fill="{c1}"/>')
        p.append(f'<rect x="{x2:.1f}" y="{y2:.1f}" width="{bw}" height="{h2:.1f}" rx="5" fill="{c2}" opacity="0.92"/>')
        p.append(f'<text x="{x1+bw/2:.1f}" y="{y1-6:.1f}" text-anchor="middle" fill="#f8fafc" font-size="14" font-weight="700">{c_tps:.1f}</text>')
        p.append(f'<text x="{x2+bw/2:.1f}" y="{y2-6:.1f}" text-anchor="middle" fill="#cbd5e1" font-size="13.5" font-weight="600">{p_tps:.1f}</text>')
        p.append(f'<rect x="{cx-50:.1f}" y="{pt+ch-24:.1f}" width="100" height="19" rx="4" fill="#0f172a" opacity="0.84"/>')
        p.append(f'<text x="{cx:.1f}" y="{pt+ch-10.5:.1f}" text-anchor="middle" fill="#e2e8f0" font-size="11.5">{temp_s}</text>')
        tcol = "#4ade80" if "S3V2_IQ3" in rid else ("#fbbf24" if "S3R2C" in rid else "#e2e8f0")
        p.append(f'<text x="{cx:.1f}" y="{pt+ch+22:.1f}" text-anchor="middle" fill="{tcol}" font-size="13.5" font-weight="700">{rid}</text>')
        p.append(f'<text x="{cx:.1f}" y="{pt+ch+40:.1f}" text-anchor="middle" fill="#cbd5e1" font-size="12">{lbl}</text>')
        p.append(f'<text x="{cx:.1f}" y="{pt+ch+57:.1f}" text-anchor="middle" fill="#94a3b8" font-size="11.5">{sub}</text>')
    p.append("</svg>")
    return "\n".join(p)


HTML_S3 = f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"/>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1600px; height: 960px;
    background: linear-gradient(145deg, #0b1120 0%, #0f172a 55%, #111827 100%);
    font-family: "Microsoft YaHei", "PingFang TC", sans-serif; color: #f8fafc;
    padding: 24px 34px; display: flex; flex-direction: column; gap: 15px;
  }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 1px solid #334155; padding-bottom: 12px; }}
  .h-title {{ font-size: 27px; font-weight: 800; }}
  .h-sub {{ font-size: 14.5px; color: #94a3b8; margin-top: 4px; }}
  .badge {{ padding: 6px 13px; border-radius: 999px; font-size: 13px; font-weight: 700; border: 1px solid #22c55e; color: #4ade80; background: rgba(34,197,94,0.12); }}
  .card {{ background: rgba(30,41,59,0.78); border: 1px solid #334155; border-radius: 14px; padding: 15px 22px; }}
  .card-hd {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }}
  .card-title {{ font-size: 16.5px; font-weight: 700; white-space: nowrap; }}
  .legend {{ display: flex; gap: 14px; font-size: 12.5px; color: #cbd5e1; white-space: nowrap; }}
  .lg-dot {{ display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }}
  .grid2 {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; flex: 1; }}
  .kv-list {{ display: flex; flex-direction: column; gap: 9px; margin-top: 8px; font-size: 14px; line-height: 1.5; color: #e2e8f0; }}
  .kv-item {{ background: #0f172a; border: 1px solid #1e293b; border-radius: 8px; padding: 9px 14px; }}
  .kv-item b {{ color: #4ade80; }}
  .kv-item .warn {{ color: #fbbf24; font-weight: 700; }}
  .footer {{ background: linear-gradient(90deg, rgba(16,185,129,0.16), rgba(56,189,248,0.16)); border: 1px solid #475569; border-radius: 10px; padding: 11px 18px; font-size: 14.5px; display: flex; justify-content: space-between; }}
  .footer b {{ color: #fde047; }}
</style></head><body>
  <div class="header">
    <div>
      <div class="h-title">階段 3 滿血重測｜Antigravity＋NVIDIA Overlay 轉核顯（白賺 +526 MiB 顯存）前後對比</div>
      <div class="h-sub">RTX 5060 Laptop 8GB 空載顯存 943 MiB → 390–417 MiB｜Strata 0.1.75.1 @ 128K int8 (res 20K) + Q2_0 MTP + w6 + async</div>
    </div>
    <div class="badge">IQ3 128K 突破 81.3 tok/s（1,706 槽・0 讀盤・100/100）</div>
  </div>

  <div class="card">
    <div class="card-hd">
      <div class="card-title">① 轉核顯前後 128K 生成速度 (Decode) 實測對照（左柱：程式碼｜右柱：中文寫作）</div>
      <div class="legend">
        <span><i class="lg-dot" style="background:#0284c7;"></i>清顯存前 (943 MiB 空載)</span>
        <span><i class="lg-dot" style="background:#22c55e;"></i>清顯存後 (390 MiB 空載)</span>
        <span><i class="lg-dot" style="background:#64748b;"></i>IQ4 觸發 32G RAM 讀盤退化</span>
      </div>
    </div>
    {build_s3_svg()}
  </div>

  <div class="grid2">
    <div class="card">
      <div class="card-title">② 為什麼轉核顯讓 UD-IQ3_XXS 直接大爆發？</div>
      <div class="kv-list">
        <div class="kv-item">• <b>日常多工版（resv 1024）</b>：槽位 1,062 → <b>1,415 槽 (+33%)</b>，速度從 73.6/69.4 飆至 <b>79.9 / 74.1 tok/s</b>，仍穩留 <b>1,124 MiB 顯存＋6.18 GiB 記憶體</b>！</div>
        <div class="kv-item">• <b>極限滿測版（resv 640）</b>：槽位 1,512 → <b>1,706 槽</b>（反超 wiseaser 專機 1,675 槽！），程式碼破 80 大關達 <b>81.3 tok/s</b>、中文 <b>76.0 tok/s</b>、16K 讀題 <b>1,990.9 tok/s</b>、<b>0 blobs 讀檔</b>、智力 <b>100/100</b>！</div>
        <div class="kv-item">• <b>無痛日常神技</b>：僅把 Antigravity + WebView2 + NVIDIA Overlay 轉至 Intel UHD，完全不拔外接螢幕即白賺 +526 MiB 顯存！</div>
      </div>
    </div>
    <div class="card">
      <div class="card-title">③ 為什麼 UD-IQ4_XS 塞到 1,576 槽還是被 32G 記憶體卡死？</div>
      <div class="kv-list">
        <div class="kv-item">• <span class="warn">硬體物理天花板實錘</span>：即使壓到 resv 448 + budget 12.8G、GPU 命中率飆到 <b>76.1%</b>，因專家總量 16.25 GiB 仍溢出 14.5G 頁鎖紅線，當系統可用 RAM 稍微波動（20.6G vs 23.2G）即退回無快取直讀 SSD（單輪讀盤 <b>6.7–13.9 GB</b>）！</div>
        <div class="kv-item">• <b>結論升級</b>：Strata 陣營裡，<b>UD-IQ3_XXS @ 128K</b> 穩坐「日常多工＋長上下文 500K–1M」雙料王者；而 4-bit 高精度＋極速純淨推理的接力棒，直接交給階段 4 的 <b>Basalt 0.7.1 + NVFP4</b>！</div>
      </div>
    </div>
  </div>

  <div class="footer">
    <span>🏆 <b>Strata 128K 日常主力（模式 1 頭號候選）</b>：UD-IQ3_XXS (`S3V2_daily`) → <b>79.9 / 74.1 tok/s</b>｜留 6.2G RAM｜0 讀盤</span>
    <span>📌 <b>顯存清理成果</b>：943 MiB → 390 MiB（休眠更低至 90 MiB），同步助推階段 4 Basalt 滿血起飛！</span>
  </div>
</body></html>"""


# =========================================================================
# CHART 2: Stage 4 Basalt 0.7.1 NVFP4 Optimization & Strata Cross-Engine Showdown
# =========================================================================
S4_BARS = [
    ("Strata IQ4\n極限封頂", "S3R2C", 64.7, 68.0, 2159.9, "70°C/104W", "strata"),
    ("Strata IQ3\n128K極限 ★", "S3V2_640", 81.3, 76.0, 1990.9, "74°C/111W", "strata_win"),
    ("Basalt 128K\n未調優(缺暫存)", "S4C", 65.0, 51.1, 5371.0, "71°C/107W", "b_low"),
    ("Basalt 64K\nMTP 基線", "S4B", 80.9, 72.5, 4910.0, "69°C/97W", "b_ok"),
    ("Basalt 128K\n無損 w6", "S4G", 89.3, 76.1, 4979.0, "72°C/113W", "b_good"),
    ("Basalt 128K\n無損封頂 🏆", "S4J (w10)", 88.0, 78.4, 5044.0, "70°C/103W", "b_win"),
    ("Basalt 128K\n模式3 Turbo 🔥", "S4H (w6)", 88.2, 84.6, 4924.0, "70°C/98W", "b_turbo"),
    ("Basalt 128K\nDFlash2實驗*", "S4K (有超時)", 118.0, 78.5, 5710.0, "70°C/97W", "b_exp"),
]

S4_COLORS = {
    "strata": ("#64748b", "#94a3b8"),
    "strata_win": ("#0ea5e9", "#38bdf8"),
    "b_low": ("#475569", "#64748b"),
    "b_ok": ("#6366f1", "#818cf8"),
    "b_good": ("#8b5cf6", "#a78bfa"),
    "b_win": ("#10b981", "#34d399"),
    "b_turbo": ("#f59e0b", "#fbbf24"),
    "b_exp": ("#ec4899", "#f472b6"),
}


def build_s4_decode_svg() -> str:
    W, H = 1480, 385
    pl, pr, pt, pb = 54, 20, 44, 102
    cw, ch = W - pl - pr, H - pt - pb
    max_y = 132.0
    n = len(S4_BARS)
    step = cw / n
    bw = 44
    p = [f'<svg width="{W}" height="{H}" viewBox="0 0 {W} {H}" xmlns="http://www.w3.org/2000/svg">']
    for tick in (0, 30, 60, 90, 120):
        y = pt + ch - (tick / max_y) * ch
        p.append(f'<line x1="{pl}" y1="{y:.1f}" x2="{W-pr}" y2="{y:.1f}" stroke="#334155" stroke-dasharray="4 4"/>')
        p.append(f'<text x="{pl-10}" y="{y+4:.1f}" text-anchor="end" fill="#94a3b8" font-size="13">{tick}</text>')
    sep_x = pl + 2 * step
    p.append(f'<line x1="{sep_x:.1f}" y1="{pt-18}" x2="{sep_x:.1f}" y2="{H-12}" stroke="#f43f5e" stroke-dasharray="6 5" stroke-width="2" opacity="0.8"/>')
    p.append(f'<text x="{pl+1.0*step:.1f}" y="22" text-anchor="middle" fill="#38bdf8" font-size="14.5" font-weight="700">◀ Strata 0.1.75.1 封頂基準 ▶</text>')
    p.append(f'<text x="{pl+5.0*step:.1f}" y="22" text-anchor="middle" fill="#4ade80" font-size="14.5" font-weight="700">◀ Basalt v0.7.1 + NVFP4 (原生 Blackwell sm_120 4-bit) 調優演進 ▶</text>')

    for idx, (lbl, tag, c_tps, p_tps, pp16, temp_s, style) in enumerate(S4_BARS):
        cx = pl + (idx + 0.5) * step
        c1, c2 = S4_COLORS[style]
        h1, h2 = (c_tps / max_y) * ch, (p_tps / max_y) * ch
        y1, y2 = pt + ch - h1, pt + ch - h2
        x1, x2 = cx - bw - 3, cx + 3
        p.append(f'<rect x="{x1:.1f}" y="{y1:.1f}" width="{bw}" height="{h1:.1f}" rx="5" fill="{c1}"/>')
        p.append(f'<rect x="{x2:.1f}" y="{y2:.1f}" width="{bw}" height="{h2:.1f}" rx="5" fill="{c2}" opacity="0.92"/>')
        p.append(f'<text x="{x1+bw/2:.1f}" y="{y1-6:.1f}" text-anchor="middle" fill="#f8fafc" font-size="13.5" font-weight="700">{c_tps:.1f}</text>')
        p.append(f'<text x="{x2+bw/2:.1f}" y="{y2-6:.1f}" text-anchor="middle" fill="#cbd5e1" font-size="13" font-weight="600">{p_tps:.1f}</text>')
        p.append(f'<rect x="{cx-46:.1f}" y="{pt+ch-23:.1f}" width="92" height="18" rx="4" fill="#0f172a" opacity="0.84"/>')
        p.append(f'<text x="{cx:.1f}" y="{pt+ch-10:.1f}" text-anchor="middle" fill="#e2e8f0" font-size="11">{temp_s}</text>')
        l1, l2 = lbl.split("\n")
        tcol = "#4ade80" if style == "b_win" else ("#fbbf24" if style == "b_turbo" else ("#f472b6" if style == "b_exp" else "#e2e8f0"))
        p.append(f'<text x="{cx:.1f}" y="{pt+ch+21:.1f}" text-anchor="middle" fill="{tcol}" font-size="13" font-weight="700">{l1}</text>')
        p.append(f'<text x="{cx:.1f}" y="{pt+ch+39:.1f}" text-anchor="middle" fill="{tcol}" font-size="12.5" font-weight="700">{l2}</text>')
        p.append(f'<text x="{cx:.1f}" y="{pt+ch+56:.1f}" text-anchor="middle" fill="#94a3b8" font-size="11.5">{tag}</text>')
    p.append("</svg>")
    return "\n".join(p)


PREFILL_S4 = [
    ("Strata UD-IQ3_XXS 128K 極限 (S3V2)", 1990.9, "#38bdf8", "1,990.9 tok/s (基準 1.00×)"),
    ("Strata UD-IQ4_XS 128K 極限 (S3R2)", 2159.9, "#0ea5e9", "2,159.9 tok/s (1.08×)"),
    ("Basalt 128K Turbo 模式3 (S4H) ★", 4924.0, "#f59e0b", "4,924.0 tok/s (2.47×!)"),
    ("Basalt 128K 無損封頂 (S4J) 🏆", 5044.0, "#10b981", "5,044.0 tok/s (2.53×!!)"),
    ("Basalt 128K DFlash 2 (S4K 實驗)", 5710.0, "#ec4899", "5,710.0 tok/s (2.87×!!)"),
]

Q_SPEEDS = [
    ("Q1 邏輯數學 (25/25)", 102.5, 98.9, "#10b981"),
    ("Q2 程式碼除錯+單測 (25/25)", 91.0, 87.4, "#22c55e"),
    ("Q3 嚴格 Tool JSON (25/25)", 88.1, 93.9, "#f59e0b"),
    ("中文長篇寫作 (Prose)", 78.4, 84.6, "#38bdf8"),
    ("Python 程式碼 (Code)", 88.0, 88.2, "#a78bfa"),
]


def build_pp_bars() -> str:
    out = []
    for lbl, val, col, note in PREFILL_S4:
        pct = min(100.0, val / 6000.0 * 100.0)
        out.append(f"""
        <div class="hbar-row">
          <div class="hbar-lbl">{lbl}</div>
          <div class="hbar-track">
            <div class="hbar-fill" style="width:{pct:.1f}%;background:{col};"></div>
            <span class="hbar-val">{note}</span>
          </div>
        </div>""")
    return "\n".join(out)


def build_q_table() -> str:
    rows = []
    for name, s4j, s4h, _ in Q_SPEEDS:
        rows.append(f"""
        <tr>
          <td style="font-weight:700;color:#f8fafc;">{name}</td>
          <td style="text-align:right;color:#4ade80;font-weight:700;">{s4j:.1f} t/s</td>
          <td style="text-align:right;color:#fbbf24;font-weight:700;">{s4h:.1f} t/s</td>
        </tr>""")
    return "\n".join(rows)


HTML_S4 = f"""<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"/>
<style>
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    width: 1600px; height: 1100px;
    background: linear-gradient(145deg, #0b1120 0%, #0f172a 55%, #111827 100%);
    font-family: "Microsoft YaHei", "PingFang TC", sans-serif; color: #f8fafc;
    padding: 22px 34px; display: flex; flex-direction: column; gap: 13px;
  }}
  .header {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 1px solid #334155; padding-bottom: 11px; gap: 12px; }}
  .h-title {{ font-size: 25px; font-weight: 800; white-space: nowrap; }}
  .h-sub {{ font-size: 14px; color: #94a3b8; margin-top: 4px; }}
  .badges {{ display: flex; gap: 8px; flex-shrink: 0; }}
  .badge {{ padding: 5px 11px; border-radius: 999px; font-size: 12.2px; font-weight: 700; white-space: nowrap; }}
  .b1 {{ border: 1px solid #10b981; color: #4ade80; background: rgba(16,185,129,0.14); }}
  .b2 {{ border: 1px solid #f59e0b; color: #fbbf24; background: rgba(245,158,11,0.14); }}
  .card {{ background: rgba(30,41,59,0.78); border: 1px solid #334155; border-radius: 14px; padding: 15px 22px; }}
  .card-hd {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }}
  .card-title {{ font-size: 16.5px; font-weight: 700; white-space: nowrap; }}
  .legend {{ display: flex; gap: 14px; font-size: 12.5px; color: #cbd5e1; white-space: nowrap; }}
  .lg-dot {{ display: inline-block; width: 11px; height: 11px; border-radius: 3px; margin-right: 5px; vertical-align: -1px; }}
  .grid2 {{ display: grid; grid-template-columns: 1.08fr 0.92fr; gap: 16px; flex: 1; }}
  .hbar-list {{ display: flex; flex-direction: column; gap: 9px; margin-top: 8px; }}
  .hbar-row {{ display: flex; flex-direction: column; gap: 3px; }}
  .hbar-lbl {{ font-size: 13px; font-weight: 700; color: #e2e8f0; }}
  .hbar-track {{ position: relative; height: 24px; background: #0f172a; border-radius: 6px; overflow: hidden; border: 1px solid #1e293b; }}
  .hbar-fill {{ height: 100%; border-radius: 5px; }}
  .hbar-val {{ position: absolute; right: 10px; top: 3px; font-size: 12.5px; font-weight: 700; color: #f8fafc; text-shadow: 0 1px 3px rgba(0,0,0,0.85); }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 8px; font-size: 13.5px; }}
  th, td {{ padding: 8px 10px; border-bottom: 1px solid #334155; }}
  th {{ text-align: left; color: #94a3b8; font-size: 12.5px; background: #0f172a; }}
  .note-box {{ margin-top: 10px; padding: 9px 12px; border-radius: 8px; background: rgba(15,23,42,0.85); border: 1px solid #334155; font-size: 12.8px; color: #cbd5e1; line-height: 1.48; }}
  .note-box b {{ color: #fde047; }}
  .footer {{ background: linear-gradient(90deg, rgba(16,185,129,0.16), rgba(245,158,11,0.16)); border: 1px solid #475569; border-radius: 10px; padding: 11px 18px; font-size: 14px; display: flex; justify-content: space-between; }}
  .footer b {{ color: #fde047; }}
</style></head><body>
  <div class="header">
    <div>
      <div class="h-title">階段 4 實測調優｜Basalt v0.7.1 NVFP4 (50 系專屬) vs Strata 跨引擎對決</div>
      <div class="h-sub">RTX 5060 Laptop 8GB (Blackwell sm_120) + i7-13700HX + 32GB DDR5｜14 組完整實測｜100% 專家進顯存+RAM（0 GB 專家讀盤）</div>
    </div>
    <div class="badges">
      <div class="badge b1">無損 S4J：Q1 102.5・16K 5,044 t/s・0 錯</div>
      <div class="badge b2">模式3 S4H：寫作 84.6・JSON 93.9・98W</div>
    </div>
  </div>

  <div class="card">
    <div class="card-hd">
      <div class="card-title">① 128K Decode 速度演進與跨引擎對照（左柱：程式碼｜右柱：中文寫作｜皆 100/100 滿分，*S4K 除外）</div>
      <div class="legend">
        <span><i class="lg-dot" style="background:#38bdf8;"></i>Strata 冠軍基準</span>
        <span><i class="lg-dot" style="background:#10b981;"></i>Basalt 無損冠軍 (S4J)</span>
        <span><i class="lg-dot" style="background:#f59e0b;"></i>Basalt 模式3 Turbo (S4H)</span>
        <span><i class="lg-dot" style="background:#ec4899;"></i>DFlash 2 實驗峰 (WDDM 偶發超時)</span>
      </div>
    </div>
    {build_s4_decode_svg()}
  </div>

  <div class="grid2">
    <div class="card">
      <div class="card-title">② 16K 長文讀題 (Prefill)：Basalt 原生 FP4 Tensor Core 直接 2.5× 輾壓 Strata！</div>
      <div class="hbar-list">
        {build_pp_bars()}
      </div>
      <div class="note-box">
        <b>調優核心突破</b>：① 複用 Strata CUDA 13 DLL 零下載跑通；② 改用 <b>Elastic KV + adapt 4/48 + ckpt 512M</b> 徹底根治 128K 換入暫存不足與 WDDM 超時；③ 掃描證實 Basalt 最佳執行緒為 <b>w10</b>（無損）/ <b>w6</b>（Turbo）；④ <b>MTP 0 超時完勝 DFlash 2</b>（DFlash 2 雖飆 118 t/s 但在 8G WDDM 下長鏈會超時）。
      </div>
    </div>

    <div class="card">
      <div class="card-title">③ Basalt 雙冠全題型實測速度（S4J 無損 vs S4H 模式 3，皆 0 錯誤 & 100/100 滿分）</div>
      <table>
        <thead>
          <tr><th>測試題型（統一 100 分題庫）</th><th style="text-align:right;">S4J 無損封頂 (w10)</th><th style="text-align:right;">S4H 模式3 Turbo (w6)</th></tr>
        </thead>
        <tbody>
          {build_q_table()}
          <tr><td style="color:#94a3b8;">冷啟動 / 溫控功耗 / 最低餘量 RAM</td><td style="text-align:right;color:#e2e8f0;">15.7s｜70°C/103W｜3.45G</td><td style="text-align:right;color:#e2e8f0;">15.6s｜70°C/98W｜3.49G</td></tr>
        </tbody>
      </table>
      <div class="note-box">
        <b>跨引擎分工定調</b>：Basalt 在 <b>64K–128K 純淨推理（模式 2）與極限壓榨（模式 3）</b>全面輾壓 Strata（快 10–30%、讀題快 2.5×、涼 4°C）；但 <b>256K 以上</b>（S4I 實測掉回 58 t/s）與 <b>日常開多網頁（需 ≥6G 餘量 RAM）</b>仍由 <b>Strata UD-IQ3_XXS</b> 稱王！
      </div>
    </div>
  </div>

  <div class="footer">
    <span>🏆 <b>模式 2 純淨推理機頭號冠軍</b>：Basalt S4J（128K 無損 4-bit｜Q1 102.5・Code 88.0・16K 5,044 t/s｜0 錯・70°C）</span>
    <span>🔥 <b>模式 3 極限輔助頭號冠軍</b>：Basalt S4H（Prose 84.6・JSON 93.9 t/s・100/100｜僅 98W！）</span>
  </div>
</body></html>"""

render_html_to_png(HTML_S3, OUT_S3_A, width=1600, height=960)
shutil.copy2(OUT_S3_A, OUT_S3_B)
render_html_to_png(HTML_S4, OUT_S4, width=1600, height=1100)
print("Generated:", OUT_S3_A, OUT_S3_B, OUT_S4)
