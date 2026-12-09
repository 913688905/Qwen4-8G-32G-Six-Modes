#!/usr/bin/env python3
"""Render Stage 4c Basalt v0.7.1 Optimization & Stability Cliff Dashboard (HiDPI PNG via Edge)."""

from __future__ import annotations

import subprocess
from pathlib import Path

EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05c_Basalt071進階壓榨測試\charts")
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_PNG = OUT_DIR / "basalt_4c_optimization_vs_strata.png"
TMP_HTML = OUT_DIR / "_tmp_basalt_4c.html"

HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1920px; height: 1120px; overflow: hidden;
    background: #0b1120; color: #f1f5f9;
    font-family: "Microsoft YaHei", "PingFang TC", "Segoe UI", sans-serif;
    padding: 34px 40px 26px 40px;
    display: flex; flex-direction: column; justify-content: space-between;
  }
  .header { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1e293b; padding-bottom: 16px; }
  .title { font-size: 32px; font-weight: 800; color: #f8fafc; letter-spacing: 0.4px; }
  .subtitle { font-size: 16px; color: #94a3b8; margin-top: 6px; }
  .badge { background: linear-gradient(135deg, #0284c7, #2563eb); color: #fff; font-size: 15px; font-weight: 700; padding: 8px 16px; border-radius: 8px; }
  .grid { display: grid; grid-template-columns: 1.18fr 0.82fr; gap: 26px; margin-top: 20px; flex: 1; }
  .card {
    background: #111827; border: 1px solid #1f2937; border-radius: 14px;
    padding: 22px 24px; display: flex; flex-direction: column;
  }
  .card-title { font-size: 20px; font-weight: 700; color: #38bdf8; margin-bottom: 6px; }
  .card-sub { font-size: 13.5px; color: #94a3b8; margin-bottom: 16px; }
  .legend { display: flex; gap: 18px; font-size: 13px; color: #cbd5e1; margin-bottom: 14px; flex-wrap: wrap; }
  .leg-item { display: flex; align-items: center; gap: 6px; }
  .dot { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }

  .bar-group { margin-bottom: 14px; }
  .row-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 5px; }
  .row-name { font-size: 15px; font-weight: 700; color: #f8fafc; }
  .row-meta { font-size: 12.5px; color: #94a3b8; }
  .bars { display: flex; flex-direction: column; gap: 4px; }
  .bar-line { display: flex; align-items: center; gap: 8px; height: 17px; }
  .bar-lbl { width: 64px; font-size: 11.5px; color: #94a3b8; text-align: right; flex-shrink: 0; }
  .bar-track { flex: 1; height: 15px; background: #1e293b; border-radius: 4px; overflow: hidden; position: relative; }
  .bar-fill { height: 100%; border-radius: 4px; }
  .bar-val { width: 62px; font-size: 12.5px; font-weight: 700; color: #f8fafc; text-align: left; flex-shrink: 0; }

  .tag-ok { display: inline-block; background: #064e3b; color: #34d399; font-size: 11.5px; font-weight: 700; padding: 1px 7px; border-radius: 4px; margin-left: 6px; }
  .tag-warn { display: inline-block; background: #78350f; color: #fbbf24; font-size: 11.5px; font-weight: 700; padding: 1px 7px; border-radius: 4px; margin-left: 6px; }
  .tag-bad { display: inline-block; background: #7f1d1d; color: #fca5a5; font-size: 11.5px; font-weight: 700; padding: 1px 7px; border-radius: 4px; margin-left: 6px; }

  table { width: 100%; border-collapse: collapse; font-size: 13px; margin-top: 6px; }
  th { background: #1e293b; color: #38bdf8; text-align: left; padding: 8px 8px; font-weight: 700; border-bottom: 1px solid #334155; }
  td { padding: 8px 8px; border-bottom: 1px solid #1f2937; color: #e2e8f0; }
  tr.hl td { background: rgba(14, 165, 233, 0.12); font-weight: 700; }
  tr.warn td { background: rgba(245, 158, 11, 0.08); }
  tr.bad td { background: rgba(239, 68, 68, 0.10); }

  .callout-box {
    margin-top: auto; background: #0f172a; border-left: 4px solid #38bdf8;
    border-radius: 8px; padding: 14px 16px; font-size: 13.5px; line-height: 1.55; color: #cbd5e1;
  }
  .callout-box strong { color: #f8fafc; }
  .footer {
    margin-top: 14px; font-size: 12.5px; color: #64748b;
    display: flex; justify-content: space-between; border-top: 1px solid #1e293b; padding-top: 10px;
  }
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title">階段 4c：Basalt 0.7.1（NVFP4）128K 同口徑進階壓榨與穩定性懸崖實測</div>
      <div class="subtitle">RTX 5060 Laptop 8GB (sm_120, 桌面空載 0 MiB) + i7-13700HX + 32GB DDR5｜全組統一 128K 滿窗・統一 bench_runner + 30題高壓驗證</div>
    </div>
    <div class="badge">全 128K 一致口徑對照</div>
  </div>

  <div class="grid">
    <!-- Left panel: Speed ladder -->
    <div class="card">
      <div class="card-title">一、128K 滿窗吞吐量對決：Basalt 壓榨組 vs Strata 破牆冠軍</div>
      <div class="card-sub">顯示端到端實測 Decode 速度（Code 短輸入 / Prose 中文長文 / 20K 實長 20,414 tok Decode），刻度上限 125 tok/s</div>
      <div class="legend">
        <div class="leg-item"><span class="dot" style="background:#38bdf8"></span>Code 短輸入 Decode</div>
        <div class="leg-item"><span class="dot" style="background:#a78bfa"></span>Prose 中文 Decode</div>
        <div class="leg-item"><span class="dot" style="background:#34d399"></span>20K 實長 Decode（20,414 tok）</div>
      </div>

      <!-- S4J -->
      <div class="bar-group">
        <div class="row-head">
          <span class="row-name">Basalt S4J（原無損基準｜MTP resv 896）<span class="tag-ok">30題 0超時 93.3%</span></span>
          <span class="row-meta">20K 讀題 5,044 t/s｜VRAM 6,805 MiB｜70°C / 102.5W</span>
        </div>
        <div class="bars">
          <div class="bar-line"><span class="bar-lbl">Code</span><div class="bar-track"><div class="bar-fill" style="width:70.4%;background:#38bdf8"></div></div><span class="bar-val">88.0 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">Prose</span><div class="bar-track"><div class="bar-fill" style="width:62.7%;background:#a78bfa"></div></div><span class="bar-val">78.4 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">20K 實長</span><div class="bar-track"><div class="bar-fill" style="width:70.4%;background:#34d399"></div></div><span class="bar-val">88.0 t/s</span></div>
        </div>
      </div>

      <!-- B1 -->
      <div class="bar-group">
        <div class="row-head">
          <span class="row-name">Basalt B1（純無損壓顯存｜MTP resv 448）<span class="tag-ok">Code +12.3%｜30題 96.7%</span></span>
          <span class="row-meta">20K 讀題 5,262 t/s｜VRAM 7,642 MiB｜70°C / 103.4W</span>
        </div>
        <div class="bars">
          <div class="bar-line"><span class="bar-lbl">Code</span><div class="bar-track"><div class="bar-fill" style="width:79.0%;background:#38bdf8"></div></div><span class="bar-val">98.8 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">Prose</span><div class="bar-track"><div class="bar-fill" style="width:67.9%;background:#a78bfa"></div></div><span class="bar-val">84.9 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">20K 實長</span><div class="bar-track"><div class="bar-fill" style="width:77.3%;background:#34d399"></div></div><span class="bar-val">96.6 t/s</span></div>
        </div>
      </div>

      <!-- B3 -->
      <div class="bar-group">
        <div class="row-head">
          <span class="row-name">Basalt B3（極速 MTP｜resv 448 + relax 0.2 + prior 0.75）<span class="tag-ok">MTP 破百</span></span>
          <span class="row-meta">20K 讀題 5,318 t/s｜Q1 110.4 / Q3 101.3｜72°C / 98.9W</span>
        </div>
        <div class="bars">
          <div class="bar-line"><span class="bar-lbl">Code</span><div class="bar-track"><div class="bar-fill" style="width:80.9%;background:#38bdf8"></div></div><span class="bar-val">101.1 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">Prose</span><div class="bar-track"><div class="bar-fill" style="width:68.4%;background:#a78bfa"></div></div><span class="bar-val">85.5 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">20K 實長</span><div class="bar-track"><div class="bar-fill" style="width:79.1%;background:#34d399"></div></div><span class="bar-val">98.9 t/s</span></div>
        </div>
      </div>

      <!-- B2 DFlash2 -->
      <div class="bar-group">
        <div class="row-head">
          <span class="row-name">Basalt B2（DFlash 2 spec 5｜resv 576）<span class="tag-warn">短跑封神・長跑 WDDM 超時</span></span>
          <span class="row-meta">20K 讀題 6,146 t/s｜Q1 154.9 / 單題峰 176.6｜69°C / 101W</span>
        </div>
        <div class="bars">
          <div class="bar-line"><span class="bar-lbl">Code</span><div class="bar-track"><div class="bar-fill" style="width:92.2%;background:#f59e0b"></div></div><span class="bar-val" style="color:#fbbf24">115.2 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">Prose</span><div class="bar-track"><div class="bar-fill" style="width:77.2%;background:#f59e0b"></div></div><span class="bar-val" style="color:#fbbf24">96.5 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">20K 實長</span><div class="bar-track"><div class="bar-fill" style="width:92.9%;background:#f59e0b"></div></div><span class="bar-val" style="color:#fbbf24">116.2 t/s</span></div>
        </div>
      </div>

      <!-- Strata E2B -->
      <div class="bar-group">
        <div class="row-head">
          <span class="row-name">Strata E2B（4-bit IQ4 破牆｜PIN=0 16.2G + 106K MTP）<span class="tag-ok">0超時・中文最順</span></span>
          <span class="row-meta">20K 讀題 2,261 t/s｜VRAM 6,610 MiB｜73°C / 104.1W</span>
        </div>
        <div class="bars">
          <div class="bar-line"><span class="bar-lbl">Code</span><div class="bar-track"><div class="bar-fill" style="width:77.4%;background:#0ea5e9"></div></div><span class="bar-val">96.8 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">Prose</span><div class="bar-track"><div class="bar-fill" style="width:72.6%;background:#8b5cf6"></div></div><span class="bar-val">90.7 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">20K 實長</span><div class="bar-track"><div class="bar-fill" style="width:75.5%;background:#10b981"></div></div><span class="bar-val">94.4 t/s</span></div>
        </div>
      </div>

      <!-- Strata E2E -->
      <div class="bar-group" style="margin-bottom:0">
        <div class="row-head">
          <span class="row-name">Strata E2E（3-bit IQ3 鎖頁｜12G + 106K MTP）<span class="tag-ok">0超時・最省 RAM</span></span>
          <span class="row-meta">20K 讀題 2,078 t/s｜RAM 剩 5.1–7.4G｜72°C / 105.1W</span>
        </div>
        <div class="bars">
          <div class="bar-line"><span class="bar-lbl">Code</span><div class="bar-track"><div class="bar-fill" style="width:72.4%;background:#0ea5e9"></div></div><span class="bar-val">90.5 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">Prose</span><div class="bar-track"><div class="bar-fill" style="width:67.4%;background:#8b5cf6"></div></div><span class="bar-val">84.3 t/s</span></div>
          <div class="bar-line"><span class="bar-lbl">20K 實長</span><div class="bar-track"><div class="bar-fill" style="width:70.9%;background:#10b981"></div></div><span class="bar-val">88.7 t/s</span></div>
        </div>
      </div>
    </div>

    <!-- Right panel: Stability Cliff & 30-item stress audit -->
    <div class="card">
      <div class="card-title">二、RTX 5060 8GB Windows 顯存紅線與 30 題高壓驗收</div>
      <div class="card-sub">短測 8 題常會「幸運通過」；連續 30 題硬核推理才照出真正的 WDDM 穩定邊界</div>

      <table>
        <thead>
          <tr>
            <th>配置組別 (128K)</th>
            <th>顯存保留</th>
            <th>VRAM 峰</th>
            <th>20K 讀/生</th>
            <th>30題超時</th>
            <th>30題均速 / 分</th>
          </tr>
        </thead>
        <tbody>
          <tr class="hl">
            <td>S4J 無損日常主力</td>
            <td>896 MiB</td>
            <td>6,805 MiB</td>
            <td>5,044 / 88</td>
            <td style="color:#34d399">0 次</td>
            <td>105.1 t/s｜28/30</td>
          </tr>
          <tr class="hl">
            <td>B1c 無損精準紅線</td>
            <td>576 MiB</td>
            <td>7,128 MiB</td>
            <td>~5,200 / 95</td>
            <td style="color:#34d399">0 次</td>
            <td>106.5 t/s｜24/30*</td>
          </tr>
          <tr>
            <td>B1 無損極限壓顯存</td>
            <td>448 MiB</td>
            <td>7,642 MiB</td>
            <td>5,262 / 97</td>
            <td style="color:#fbbf24">2 次(C01)</td>
            <td>105.3 t/s｜29/30</td>
          </tr>
          <tr class="bad">
            <td>B1b WDDM 換頁懸崖</td>
            <td>320 MiB</td>
            <td>7,738 MiB</td>
            <td style="color:#fca5a5">1,276 / 40</td>
            <td style="color:#fca5a5">短測即3次</td>
            <td>— (嚴重掉速)</td>
          </tr>
          <tr class="warn">
            <td>B2 DFlash 2 (spec 5)</td>
            <td>576 MiB</td>
            <td>7,468 MiB</td>
            <td>6,146 / 116</td>
            <td style="color:#fca5a5">8 次(4題斷)</td>
            <td>122.1 t/s｜21/30</td>
          </tr>
          <tr class="bad">
            <td>B4 實驗性 kv=nvfp4</td>
            <td>448 MiB</td>
            <td>7,632 MiB</td>
            <td style="color:#fca5a5">2,898 / 95</td>
            <td style="color:#fca5a5">短測即2次</td>
            <td>— (75/100 失敗)</td>
          </tr>
        </tbody>
      </table>

      <div style="margin-top:16px;">
        <div class="card-title" style="font-size:17px;margin-bottom:6px;">三、4 檔鵜鶘騎單車 SVG 實測速覽（全 128K・temp=0.4・effort=high）</div>
        <table>
          <thead>
            <tr>
              <th>模式檔位</th>
              <th>引擎 / 量化</th>
              <th>鵜鶘速</th>
              <th>耗時</th>
              <th>SVG</th>
              <th>溫耗 / 餘RAM</th>
            </tr>
          </thead>
          <tbody>
            <tr class="hl">
              <td>Basalt 平時用</td>
              <td>NVFP4 S4J (896)</td>
              <td style="color:#38bdf8">112.0 t/s</td>
              <td>50.2s</td>
              <td>4.99 KB</td>
              <td>70°C/107W｜4.0G</td>
            </tr>
            <tr class="hl">
              <td>Basalt 滿速用</td>
              <td>NVFP4 B3 (448)</td>
              <td style="color:#34d399">114.9 t/s</td>
              <td>57.8s</td>
              <td>4.91 KB</td>
              <td>69°C/96W｜4.0G</td>
            </tr>
            <tr>
              <td>Strata 平時用</td>
              <td>IQ3 106K (1024)</td>
              <td>101.3 t/s</td>
              <td>36.8s</td>
              <td>5.29 KB</td>
              <td>70°C/104W｜7.4G</td>
            </tr>
            <tr>
              <td>Strata 滿速用</td>
              <td>IQ4 破牆 (448)</td>
              <td>106.7 t/s</td>
              <td>51.3s</td>
              <td>5.54 KB</td>
              <td>71°C/115W｜3.8G</td>
            </tr>
          </tbody>
        </table>
      </div>

      <div class="callout-box" style="margin-top:16px;">
        <strong>🎯 核心結論（Windows 8GB RTX 5060 雙引擎黃金法則）：</strong><br>
        1. <strong>Basalt 0.7.1 顯存安全線精準鎖定在 <code>576–896 MiB</code></strong>：降到 448 MiB 可把無損 MTP 拉上 <strong>98.8 / 20K 96.6 t/s</strong>（30 題衝出 29/30），但在 6,400+ tok 超長單題偶發超時；<strong><code>576 MiB</code> 則是 30 題 0 超時且均速 106.5 t/s</strong> 的純推理甜點；日常多工留 <code>896 MiB</code>（S4J）最穩。<br>
        2. <strong>DFlash 2 證偽</strong>：雖可跑出 <strong>155–176.6 t/s</strong> 恐怖短跑峰值，但 Windows 8GB WDDM 下長跑仍會間歇觸發 5 秒驗證死鎖，嚴禁作主力模式。<br>
        3. <strong>4 份鵜鶘 SVG 全數 101–115 t/s 滿血成圖</strong>（畫風精緻無崩壞，已存入 <code>07_鵜鶘測試合集_影片對比專用</code>）。
      </div>
    </div>
  </div>

  <div class="footer">
    <span>*註：Basalt GPU/CPU 混合計算存在微末浮點捨入差異（官方文檔已明載），三次無損 NVFP4 30 題測試均分 27.0/30 (90.0%)，顯著領先 Strata 3-bit。</span>
    <span>資料來源：<BENCH_DATA_ROOT>\05c_Basalt071進階壓榨測試\raw\ ｜ 2026-12-08</span>
  </div>
</body>
</html>
"""

TMP_HTML.write_text(HTML, encoding="utf-8")
cmd = [
    EDGE_EXE,
    "--headless=new",
    "--disable-gpu",
    "--hide-scrollbars",
    "--force-device-scale-factor=2",
    "--window-size=1920,1120",
    f"--screenshot={OUT_PNG}",
    TMP_HTML.as_uri(),
]
subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
TMP_HTML.unlink(missing_ok=True)
print(f"Rendered: {OUT_PNG} ({OUT_PNG.stat().st_size // 1024} KB)")
