#!/usr/bin/env python3
"""Render Stage 5 Ultra-Long Context (512K & 1M Native) + HB13 1M IQ Showdown Dashboard (HiDPI PNG via Edge)."""

from __future__ import annotations

import subprocess
from pathlib import Path

EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\02_Phase2_長上下文128K與512K\charts")
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_PNG = OUT_DIR / "stage5_1m_longctx_dashboard.png"
TMP_HTML = OUT_DIR / "_tmp_stage5.html"

HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1920px; height: 1180px; overflow: hidden;
    background: #0b1120; color: #f1f5f9;
    font-family: "Microsoft YaHei", "PingFang TC", "Segoe UI", sans-serif;
    padding: 26px 36px 20px 36px;
    display: flex; flex-direction: column; justify-content: space-between;
  }
  .header { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1e293b; padding-bottom: 12px; gap: 16px; }
  .title { font-size: 26px; font-weight: 800; color: #f8fafc; letter-spacing: 0.2px; white-space: nowrap; }
  .subtitle { font-size: 13.8px; color: #94a3b8; margin-top: 4px; }
  .badge { background: linear-gradient(135deg, #059669, #2563eb); color: #fff; font-size: 13.5px; font-weight: 700; padding: 8px 14px; border-radius: 8px; white-space: nowrap; flex-shrink: 0; }

  .kpi-strip { display: grid; grid-template-columns: repeat(4, 1fr); gap: 14px; margin-top: 13px; }
  .kpi { background: #111827; border: 1px solid #1f2937; border-radius: 11px; padding: 11px 15px; border-left: 4px solid #38bdf8; }
  .kpi.green { border-left-color: #10b981; }
  .kpi.gold { border-left-color: #f59e0b; }
  .kpi.purple { border-left-color: #a855f7; }
  .kpi-lbl { font-size: 12px; color: #94a3b8; font-weight: 600; }
  .kpi-val { font-size: 22px; font-weight: 800; color: #f8fafc; margin-top: 2px; }
  .kpi-sub { font-size: 11.6px; color: #cbd5e1; margin-top: 2px; }

  .grid { display: grid; grid-template-columns: 1.03fr 0.97fr; gap: 20px; margin-top: 14px; flex: 1; }
  .col { display: flex; flex-direction: column; gap: 15px; }
  .card {
    background: #111827; border: 1px solid #1f2937; border-radius: 13px;
    padding: 15px 19px; display: flex; flex-direction: column;
  }
  .card-title { font-size: 17.5px; font-weight: 700; color: #38bdf8; margin-bottom: 3px; }
  .card-sub { font-size: 12.2px; color: #94a3b8; margin-bottom: 10px; }

  .bar-group { margin-bottom: 10px; }
  .row-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 3px; }
  .row-name { font-size: 13.4px; font-weight: 700; color: #f8fafc; }
  .row-meta { font-size: 11.4px; color: #94a3b8; }
  .bar-line { display: flex; align-items: center; gap: 8px; height: 17px; }
  .bar-lbl { width: 82px; font-size: 11.3px; color: #94a3b8; text-align: right; flex-shrink: 0; white-space: nowrap; }
  .bar-track { flex: 1; height: 14px; background: #1e293b; border-radius: 4px; overflow: hidden; }
  .bar-fill { height: 100%; border-radius: 4px; }
  .bar-val { width: 170px; font-size: 11.8px; font-weight: 700; color: #f8fafc; text-align: left; flex-shrink: 0; white-space: nowrap; }

  .tag-win { display: inline-block; background: #064e3b; color: #34d399; font-size: 10.6px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }
  .tag-blue { display: inline-block; background: #1e3a8a; color: #93c5fd; font-size: 10.6px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }
  .tag-fail { display: inline-block; background: #7f1d1d; color: #fca5a5; font-size: 10.6px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }

  table { width: 100%; border-collapse: collapse; font-size: 11.8px; }
  th { background: #1e293b; color: #cbd5e1; font-weight: 700; padding: 6px 6px; text-align: center; border-bottom: 1px solid #334155; white-space: nowrap; }
  th:first-child, td:first-child { text-align: left; padding-left: 8px; }
  td { padding: 5.5px 6px; text-align: center; border-bottom: 1px solid #1e293b; color: #e2e8f0; white-space: nowrap; }
  tr.hl { background: rgba(16, 185, 129, 0.13); font-weight: 700; }
  tr.hl td { color: #ecfdf5; }
  tr.hl2 { background: rgba(56, 189, 248, 0.10); }
  .ok { color: #34d399; font-weight: 700; }
  .gold-txt { color: #fbbf24; font-weight: 700; }
  .bad { color: #f87171; font-weight: 700; }

  .callout {
    background: #0f172a; border: 1px solid #334155; border-left: 4px solid #10b981;
    border-radius: 8px; padding: 10px 13px; font-size: 11.8px; line-height: 1.5; color: #cbd5e1; margin-top: 8px;
  }
  .callout strong { color: #f8fafc; }
  code { background: #1e293b; color: #7dd3fc; padding: 1px 4px; border-radius: 3px; font-family: "Consolas", "Microsoft YaHei", monospace; font-size: 11.2px; }

  .footer {
    display: flex; justify-content: space-between; font-size: 11.8px; color: #64748b;
    border-top: 1px solid #1e293b; padding-top: 8px; margin-top: 10px;
  }
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title">階段 5｜Qwen4-35B-A3B 8GB筆電「原生 1M 百萬上下文」四強淘汰賽與 HB13 智力驗收</div>
      <div class="subtitle">RTX 5060 Laptop 8GB (CUDA 13.0) + i7-13700HX + 32GB DDR5 ｜ 實吃 961,929 tokens (108.7 萬中文字) 命中率 / 幻覺率 / 續寫 / 30 題同規格智力全實測</div>
    </div>
    <div class="badge">🏆 模式 4 鎖定：Strata 0.1.77 GSQ-IQ3 + 1207 MTP (1M q4_0)</div>
  </div>

  <div class="kpi-strip">
    <div class="kpi green">
      <div class="kpi-lbl">1M 原生上限實測（免 YaRN 外推）</div>
      <div class="kpi-val">961,929 tok</div>
      <div class="kpi-sub">實吃 1,087,504 中文字・0 超時・0 SSD 專家讀取</div>
    </div>
    <div class="kpi">
      <div class="kpi-lbl">全域 8 針命中率 ／ 3 陷阱幻覺率</div>
      <div class="kpi-val">100% ／ 0.0%</div>
      <div class="kpi-sub">9 個深度點累計 72/72 全命中・0/27 零幻覺・續寫 9/9</div>
    </div>
    <div class="kpi gold">
      <div class="kpi-lbl">1M 多輪寫作聊天實戰體感 (L3 q4_0)</div>
      <div class="kpi-val">TTFT 2.20s · 37.3 t/s</div>
      <div class="kpi-sub">99.9% 快取重用・VRAM 6,711M (剩 1.1G)・RAM 剩 2.96G・62°C</div>
    </div>
    <div class="kpi purple">
      <div class="kpi-lbl">1M 冠軍 30 題同規格硬核智力 (HB13)</div>
      <div class="kpi-val">26/30 (86.7%)</div>
      <div class="kpi-sub">數學 100% / 中文 85.7% / 工具 85.7% / 均速 53.4 t/s・56-60°C</div>
    </div>
  </div>

  <div class="grid">
    <!-- LEFT COLUMN -->
    <div class="col">
      <!-- PANEL 1: 4-FINALIST 1M ELIMINATION -->
      <div class="card">
        <div class="card-title">1. 四強直上 1M (1,048,576) 淘汰賽（16K/961K 實測解碼 & 專家落盤）</div>
        <div class="card-sub">從標準組與極限組各取 Strata / Basalt 最強方案直衝 1M；顯存溢出或遠遜領先者當場淘汰</div>

        <div class="bar-group">
          <div class="row-head">
            <span class="row-name">🏆 L3 標準組 Strata｜GSQ-IQ3 + 1207 MTP (1M q4_0)<span class="tag-win">1M 總冠軍</span></span>
            <span class="row-meta">VRAM 6711M (剩1100M) · RAM 剩2.96G · SSD 0 專家 · 62°C/64W</span>
          </div>
          <div class="bar-line">
            <span class="bar-lbl">961K / 16K</span>
            <div class="bar-track"><div class="bar-fill" style="width:97%; background:linear-gradient(90deg,#059669,#34d399);"></div></div>
            <span class="bar-val" style="color:#34d399;">37.3 (961K) / 48.5 (16K)</span>
          </div>
        </div>

        <div class="bar-group">
          <div class="row-head">
            <span class="row-name">🥈 L2 標準組 Strata｜GSQ-IQ3 + 1207 MTP (1M k8v4)<span class="tag-blue">高精度對照</span></span>
            <span class="row-meta">VRAM 7227M (剩584M) · RAM 剩0.50G · SSD 739專家 · 64°C/72W</span>
          </div>
          <div class="bar-line">
            <span class="bar-lbl">961K / 501K</span>
            <div class="bar-track"><div class="bar-fill" style="width:82%; background:linear-gradient(90deg,#0284c7,#38bdf8);"></div></div>
            <span class="bar-val">35.0 (961K) / 41.3 (501K)</span>
          </div>
        </div>

        <div class="bar-group">
          <div class="row-head">
            <span class="row-name">❌ C2 極限組 Strata｜GSQ-IQ3 + DFlash2 (1M q4_0)<span class="tag-fail">寫作慢 -10% 淘汰</span></span>
            <span class="row-meta">VRAM 6771M (草稿頭多吃158M) · 槽數 222 vs 346 · 60°C/88W</span>
          </div>
          <div class="bar-line">
            <span class="bar-lbl">16K 寫作探針</span>
            <div class="bar-track"><div class="bar-fill" style="width:87%; background:linear-gradient(90deg,#6366f1,#818cf8);"></div></div>
            <span class="bar-val">43.6 t/s (遜於 MTP 48.5)</span>
          </div>
        </div>

        <div class="bar-group">
          <div class="row-head">
            <span class="row-name">❌ C4 極限組 Basalt｜NVFP4 + DFlash2 (1M int8)<span class="tag-fail">爆RAM/WDDM 淘汰</span></span>
            <span class="row-meta">VRAM 7775M (僅剩36M!) · 7,515 專家落 SSD (12.4G) · 58°C/43W</span>
          </div>
          <div class="bar-line">
            <span class="bar-lbl">64-tok 短句</span>
            <div class="bar-track"><div class="bar-fill" style="width:17%; background:linear-gradient(90deg,#b91c1c,#f87171);"></div></div>
            <span class="bar-val" style="color:#fca5a5;">8.4 t/s (不支援q4串流)</span>
          </div>
        </div>

        <div class="bar-group" style="margin-bottom:2px;">
          <div class="row-head">
            <span class="row-name">❌ C3 標準組 Basalt｜NVFP4 + MTP (1M int8)<span class="tag-fail">爆RAM/WDDM 淘汰</span></span>
            <span class="row-meta">VRAM 7775M (僅剩36M!) · 7,842 專家落 SSD (12.9G) · 47°C</span>
          </div>
          <div class="bar-line">
            <span class="bar-lbl">39-tok 短句</span>
            <div class="bar-track"><div class="bar-fill" style="width:14%; background:linear-gradient(90deg,#991b1b,#ef4444);"></div></div>
            <span class="bar-val" style="color:#fca5a5;">6.82 t/s (76.6%專家在SSD)</span>
          </div>
        </div>
      </div>

      <!-- PANEL 2: HB13 1M IQ vs 128K CHAMPIONS -->
      <div class="card" style="flex:1;">
        <div class="card-title">2. 1M 冠軍智力驗收（HB13）vs 128K 主力 30 題同規格對比</div>
        <div class="card-sub">完全相同 30 題硬核測評（greedy temp=0.0, effort=low）——證實 1M + q4_0 KV 零降智、反超多組 128K！</div>
        <table>
          <thead>
            <tr>
              <th>編號與配置</th>
              <th>視窗 / KV</th>
              <th>30 題總分</th>
              <th>數/碼/工/中 (%)</th>
              <th>均速 t/s</th>
              <th>超時/落盤</th>
              <th>溫度 / 功耗</th>
            </tr>
          </thead>
          <tbody>
            <tr class="hl">
              <td>🏆 HB13 模式4 1M冠軍 (GSQ+MTP)</td>
              <td>1M / q4_0</td>
              <td class="ok">26/30 (86.7%)</td>
              <td>100 / 75 / 86 / 86</td>
              <td>53.4</td>
              <td class="ok">0 / 0</td>
              <td>56-60°C / 52W</td>
            </tr>
            <tr class="hl2">
              <td>HB10 模式2 Basalt NVFP4+MTP</td>
              <td>128K / int8</td>
              <td class="gold-txt">27/30 (90.0%)</td>
              <td>100 / 88 / 86 / 86</td>
              <td>107.5</td>
              <td>0 / 0</td>
              <td>68-69°C / 102W</td>
            </tr>
            <tr>
              <td>HB11 模式3 Strata GSQ+DFlash2</td>
              <td>128K / int8</td>
              <td>25/30 (83.3%)</td>
              <td>88 / 75 / 100 / 71</td>
              <td>134.8</td>
              <td class="ok">0 / 0</td>
              <td>71°C / 98W</td>
            </tr>
            <tr>
              <td>HB12 Strata UD-IQ4_XS+DF2</td>
              <td>128K / int8</td>
              <td>25/30 (83.3%)</td>
              <td>100 / 50 / 100 / 86</td>
              <td>131.5</td>
              <td class="ok">0 / 0</td>
              <td>69°C / 100W</td>
            </tr>
            <tr>
              <td>HB9 模式3 Basalt NVFP4+DF2</td>
              <td>128K / int8</td>
              <td>25/30 (83.3%)</td>
              <td>88 / 75 / 100 / 71</td>
              <td>133.6</td>
              <td class="bad">1 / 0</td>
              <td>68-69°C / 97W</td>
            </tr>
          </tbody>
        </table>
        <div class="callout">
          <strong>🧠 關鍵結論：</strong><code>HB13</code> 在原生 <strong>1M + q4_0 KV</strong> 下仍轟出 <strong>86.7% (26/30)</strong>（數學 8/8 滿分、中文 85.7% 還當場寫出工整七言絕句），直接超越 <code>HB9 / HB11 / HB12</code> 三組 128K <code>int8</code> 配置，且滿載僅 <strong>56–60°C / ~52W</strong> 幾乎靜音，徹底打破「4-bit KV 會降智／高幻覺」迷思！
        </div>
      </div>
    </div>

    <!-- RIGHT COLUMN -->
    <div class="col">
      <!-- PANEL 3: SVG DECAY CURVE -->
      <div class="card">
        <div class="card-title">3. 實吃上下文深度吞吐衰減曲線（42K → 961K 原生實測）</div>
        <div class="card-sub">左軸：解碼速度 (t/s) ｜ 比較 512K int8 (L1 高速甜點) 與 1M k8v4 (L2) / 1M q4_0 (L3 零落盤冠軍)</div>
        <svg viewBox="0 0 860 285" width="100%" height="265" style="background:#0f172a; border:1px solid #1e293b; border-radius:9px;">
          <!-- Gridlines Y: 0..100 t/s mapped y=245 (0) to y=30 (100) => y = 245 - v*2.15 -->
          <g stroke="#1e293b" stroke-width="1">
            <line x1="65" y1="245" x2="825" y2="245"/>
            <line x1="65" y1="202" x2="825" y2="202" stroke-dasharray="4 4"/>
            <line x1="65" y1="159" x2="825" y2="159" stroke-dasharray="4 4"/>
            <line x1="65" y1="116" x2="825" y2="116" stroke-dasharray="4 4"/>
            <line x1="65" y1="73"  x2="825" y2="73"  stroke-dasharray="4 4"/>
            <line x1="65" y1="30"  x2="825" y2="30"  stroke-dasharray="4 4"/>
          </g>
          <!-- Y labels -->
          <g fill="#94a3b8" font-size="11.5" text-anchor="end">
            <text x="56" y="249">0</text>
            <text x="56" y="206">20</text>
            <text x="56" y="163">40</text>
            <text x="56" y="120">60</text>
            <text x="56" y="77">80</text>
            <text x="56" y="34">100 t/s</text>
          </g>
          <!-- X axis ticks: 0K=65, 1000K=815 => x = 65 + tok_k * 0.75 -->
          <g fill="#94a3b8" font-size="11.5" text-anchor="middle">
            <text x="97"  y="266">42K</text>
            <text x="141" y="266">101K</text>
            <text x="258" y="266">257K</text>
            <text x="440" y="266">500K</text>
            <text x="628" y="266">751K</text>
            <text x="786" y="266">961K (~1M)</text>
          </g>

          <!-- Line 1: L1 512K int8 T1 Decode (42.8K:85.7, 101.4K:85.2, 257.4K:76.0, 496.3K:71.8) -->
          <polyline fill="none" stroke="#38bdf8" stroke-width="3.2"
            points="97,60.7 141,61.8 258,81.6 437,90.6"/>
          <g fill="#38bdf8">
            <circle cx="97"  cy="60.7" r="5"/><text x="97"  y="49" font-size="11.5" font-weight="700" text-anchor="middle">85.7</text>
            <circle cx="141" cy="61.8" r="5"/><text x="155" y="51" font-size="11.5" font-weight="700" text-anchor="start">85.2</text>
            <circle cx="258" cy="81.6" r="5"/><text x="258" y="70" font-size="11.5" font-weight="700" text-anchor="middle">76.0</text>
            <circle cx="437" cy="90.6" r="5.5"/><text x="448" y="84" font-size="12" font-weight="800" text-anchor="start">71.8 t/s (512K甜點)</text>
          </g>

          <!-- Line 2: L1 512K int8 T2 Write Decode (78.9, 79.0, 70.0, 68.3) -->
          <polyline fill="none" stroke="#818cf8" stroke-width="2.2" stroke-dasharray="6 4"
            points="97,75.4 141,75.2 258,94.5 437,98.2"/>
          <g fill="#a5b4fc" font-size="10.8" text-anchor="middle">
            <circle cx="437" cy="98.2" r="4"/>
            <text x="448" y="106" text-anchor="start">寫作 68.3 (TTFT 1.86s)</text>
          </g>

          <!-- Line 3: L2 1M k8v4 Write/T1 Decode (257K:40.8, 501K:41.3, 751K:36.1, 961K:35.0) -->
          <polyline fill="none" stroke="#f59e0b" stroke-width="3"
            points="258,157.3 441,156.2 628,167.4 786,169.8"/>
          <g fill="#fbbf24">
            <circle cx="258" cy="157.3" r="4.8"/><text x="258" y="146" font-size="11.2" font-weight="700" text-anchor="middle">40.8</text>
            <circle cx="441" cy="156.2" r="4.8"/><text x="441" y="145" font-size="11.2" font-weight="700" text-anchor="middle">41.3</text>
            <circle cx="628" cy="167.4" r="4.8"/><text x="628" y="184" font-size="11.2" font-weight="700" text-anchor="middle">36.1</text>
            <circle cx="786" cy="169.8" r="5"/><text x="795" y="191" font-size="11.5" font-weight="700" text-anchor="end">k8v4: 35.0 t/s</text>
          </g>

          <!-- Star Point: L3 1M q4_0 Champion (16K:48.5 -> 961K:37.3) -->
          <line x1="77" y1="140.7" x2="786" y2="164.8" stroke="#10b981" stroke-width="2.6" stroke-dasharray="5 3"/>
          <circle cx="77" cy="140.7" r="5" fill="#10b981"/>
          <text x="86" y="135" fill="#34d399" font-size="11.2" font-weight="700">1M q4_0 (16K: 48.5)</text>
          <circle cx="786" cy="164.8" r="7.5" fill="#10b981" stroke="#ecfdf5" stroke-width="2"/>
          <line x1="786" y1="157" x2="786" y2="136" stroke="#34d399" stroke-width="1.5" stroke-dasharray="2 2"/>
          <rect x="615" y="114" width="202" height="23" rx="5" fill="#064e3b" stroke="#34d399" stroke-width="1.2"/>
          <text x="716" y="130" fill="#ecfdf5" font-size="12" font-weight="800" text-anchor="middle">🏆 L3 q4_0: 37.3 t/s (0 SSD)</text>

          <!-- Basalt 1M collapsed floor reference -->
          <circle cx="68" cy="230.3" r="5" fill="#ef4444"/>
          <text x="78" y="234" fill="#fca5a5" font-size="11.2" font-weight="700">Basalt 1M: 6.8~8.4 t/s (7,842專家落SSD，當場淘汰)</text>

          <!-- Legend inside SVG top-right -->
          <g font-size="11.2" fill="#e2e8f0">
            <rect x="520" y="14" width="295" height="62" rx="6" fill="#111827" stroke="#334155"/>
            <line x1="532" y1="29" x2="554" y2="29" stroke="#38bdf8" stroke-width="3"/>
            <text x="560" y="33">L1 512K int8（500K內高速甜點 71.8 t/s）</text>
            <line x1="532" y1="47" x2="554" y2="47" stroke="#10b981" stroke-width="3"/>
            <text x="560" y="51">L3 1M q4_0 冠軍（0 SSD 讀取・37.3 t/s）</text>
            <line x1="532" y1="65" x2="554" y2="65" stroke="#f59e0b" stroke-width="3"/>
            <text x="560" y="69">L2 1M k8v4 對照（257K→961K 僅降 7%）</text>
          </g>
        </svg>
      </div>

      <!-- PANEL 4: FULL 9-DEPTH RETRIEVAL / HALLUCINATION / WRITING MATRIX -->
      <div class="card" style="flex:1;">
        <div class="card-title">4. 全 9 個實吃深度（42K ～ 961K）命中率・幻覺率・寫作實測表</div>
        <div class="card-sub">每檔皆換全新劇本種子防止快取洩漏；Turn 2 實測多輪熱續寫（98%–99.9% 前綴快取重用）</div>
        <table>
          <thead>
            <tr>
              <th>組別 / 實吃深度</th>
              <th>冷 Prefill</th>
              <th>T1 / T2 解碼</th>
              <th>多輪 TTFT</th>
              <th>8針命中</th>
              <th>3陷阱幻覺</th>
              <th>續寫</th>
              <th>SSD落盤</th>
              <th>溫度 / 功耗</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>L1 512K int8｜42.8K</td>
              <td>2,108.8 t/s</td>
              <td>85.7 / 78.9</td>
              <td>1.24s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td>373</td>
              <td>73°C/115W</td>
            </tr>
            <tr>
              <td>L1 512K int8｜101.4K</td>
              <td>2,080.0 t/s</td>
              <td>85.2 / 79.0</td>
              <td>1.43s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td>767</td>
              <td>75°C/116W</td>
            </tr>
            <tr>
              <td>L1 512K int8｜257.4K</td>
              <td>1,770.9 t/s</td>
              <td>76.0 / 70.0</td>
              <td>1.56s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td>1,208</td>
              <td>76°C/143W</td>
            </tr>
            <tr class="hl2">
              <td>L1 512K int8｜496.3K</td>
              <td>1,441.9 t/s</td>
              <td>71.8 / 68.3</td>
              <td>1.86s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td>1,602</td>
              <td>77°C/134W</td>
            </tr>
            <tr>
              <td>L2 1M k8v4｜257.0K</td>
              <td>722.5 t/s</td>
              <td>37.8 / 40.8</td>
              <td>1.84s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td>9,679</td>
              <td>65°C/65W</td>
            </tr>
            <tr>
              <td>L2 1M k8v4｜501.3K</td>
              <td>635.1 t/s</td>
              <td>36.0 / 41.3</td>
              <td>2.17s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td>27,836</td>
              <td>65°C/61W</td>
            </tr>
            <tr>
              <td>L2 1M k8v4｜751.1K</td>
              <td>569.4 t/s</td>
              <td>35.5 / 36.1</td>
              <td>2.44s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td>43,890</td>
              <td>67°C/67W</td>
            </tr>
            <tr>
              <td>L2 1M k8v4｜961.4K</td>
              <td>526.7 t/s</td>
              <td>34.9 / 35.0</td>
              <td>2.61s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td>55,461</td>
              <td>67°C/75W</td>
            </tr>
            <tr class="hl">
              <td>🏆 L3 1M q4_0｜961.4K</td>
              <td class="ok">577.2 t/s</td>
              <td class="ok">37.3 / 34.9</td>
              <td class="ok">2.20s</td>
              <td class="ok">8/8</td>
              <td class="ok">0/3 (0%)</td>
              <td class="ok">9/9</td>
              <td class="ok">0 !!</td>
              <td>62-68°C/64W</td>
            </tr>
          </tbody>
        </table>
        <div class="callout" style="border-left-color:#38bdf8;">
          <strong>⚙️ 8GB+32GB 筆電 1M 黃金調參秘訣：</strong>必須同時組合 <code>GSQ-RCO-IQ3_XXS</code>（全專家僅 11.28 GiB）+ <code>1207 Q2 MTP</code>（省 158M 顯存）+ <code>--kv q4_0 --kv-resident 20480</code>（KV 僅 5.63 GiB 讓全部專家塞進 RAM 達成 <strong>0 SSD 讀取</strong>）+ <code>--vram-reserve-mib 1856 --prefill 1024</code>（解鎖 1024-chunk 且保留 <strong>1.1 GiB 真實顯存徹底免疫 WDDM 降速</strong>）！若日常寫作不超過 50 萬字，可選 <code>L1 512K int8</code> 享受雙倍解碼速度（<strong>71.8 t/s</strong>）。
        </div>
      </div>
    </div>
  </div>

  <div class="footer">
    <span>測試機器：RTX 5060 Laptop 8GB (sm_120, CUDA 13.0) + i7-13700HX + 32GB DDR5-4800 ｜ 報告目錄：<BENCH_DATA_ROOT>\02_Phase2_長上下文128K與512K\</span>
    <span>2026-12-08 ｜ 100% 本機實測無造假數據（退載 VRAM 歸零確認）</span>
  </div>
</body>
</html>
"""

TMP_HTML.write_text(HTML, encoding="utf-8")
cmd = [
    EDGE_EXE,
    "--headless=new",
    "--disable-gpu",
    f"--screenshot={OUT_PNG}",
    "--window-size=1920,1180",
    "--force-device-scale-factor=1",
    "--hide-scrollbars",
    TMP_HTML.as_uri(),
]
subprocess.run(cmd, check=True)
print("Rendered:", OUT_PNG, "size=", OUT_PNG.stat().st_size, "bytes")
