#!/usr/bin/env python3
"""Render Stage 4d Basalt v0.7.1 Hardware Probe, Adapt 1/12 Breakthrough & DFlash 2 Rescue Dashboard (HiDPI PNG via Edge)."""

from __future__ import annotations

import subprocess
from pathlib import Path

EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05d_Basalt071深度探針與DFlash2搶救\charts")
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_PNG = OUT_DIR / "basalt_4d_probe_and_dflash2_rescue.png"
TMP_HTML = OUT_DIR / "_tmp_basalt_4d.html"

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
    padding: 32px 40px 24px 40px;
    display: flex; flex-direction: column; justify-content: space-between;
  }
  .header { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1e293b; padding-bottom: 14px; }
  .title { font-size: 31px; font-weight: 800; color: #f8fafc; letter-spacing: 0.4px; }
  .subtitle { font-size: 15.5px; color: #94a3b8; margin-top: 6px; }
  .badge { background: linear-gradient(135deg, #059669, #0284c7); color: #fff; font-size: 14.5px; font-weight: 700; padding: 8px 16px; border-radius: 8px; }
  .grid { display: grid; grid-template-columns: 1.12fr 0.88fr; gap: 24px; margin-top: 18px; flex: 1; }
  .card {
    background: #111827; border: 1px solid #1f2937; border-radius: 14px;
    padding: 20px 22px; display: flex; flex-direction: column;
  }
  .card-title { font-size: 19.5px; font-weight: 700; color: #38bdf8; margin-bottom: 5px; }
  .card-sub { font-size: 13px; color: #94a3b8; margin-bottom: 14px; }
  .legend { display: flex; gap: 16px; font-size: 12.5px; color: #cbd5e1; margin-bottom: 12px; flex-wrap: wrap; }
  .leg-item { display: flex; align-items: center; gap: 6px; }
  .dot { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }

  .bar-group { margin-bottom: 13px; }
  .row-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 4px; }
  .row-name { font-size: 14.5px; font-weight: 700; color: #f8fafc; }
  .row-meta { font-size: 12px; color: #94a3b8; }
  .bars { display: flex; flex-direction: column; gap: 4px; }
  .bar-line { display: flex; align-items: center; gap: 8px; height: 16px; }
  .bar-lbl { width: 68px; font-size: 11.5px; color: #94a3b8; text-align: right; flex-shrink: 0; }
  .bar-track { flex: 1; height: 14px; background: #1e293b; border-radius: 4px; overflow: hidden; }
  .bar-fill { height: 100%; border-radius: 4px; }
  .bar-val { width: 96px; font-size: 12px; font-weight: 700; color: #f8fafc; text-align: left; flex-shrink: 0; white-space: nowrap; }
  code { background: #1e293b; color: #7dd3fc; padding: 1px 5px; border-radius: 4px; font-family: "Consolas", "Microsoft YaHei", monospace; font-size: 12px; }

  .tag-ok { display: inline-block; background: #064e3b; color: #34d399; font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }
  .tag-warn { display: inline-block; background: #78350f; color: #fbbf24; font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }
  .tag-bad { display: inline-block; background: #7f1d1d; color: #fca5a5; font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }

  .hw-strip {
    display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 14px;
  }
  .hw-box {
    background: #0f172a; border: 1px solid #1e293b; border-radius: 9px; padding: 10px 12px;
  }
  .hw-k { font-size: 11.5px; color: #94a3b8; }
  .hw-v { font-size: 18px; font-weight: 800; color: #34d399; margin-top: 2px; }

  table { width: 100%; border-collapse: collapse; font-size: 12.5px; margin-top: 4px; }
  th { background: #1e293b; color: #38bdf8; text-align: left; padding: 7px 7px; font-weight: 700; border-bottom: 1px solid #334155; }
  td { padding: 7px 7px; border-bottom: 1px solid #1f2937; color: #e2e8f0; }
  tr.hl td { background: rgba(16, 185, 129, 0.14); font-weight: 700; }
  tr.hl2 td { background: rgba(56, 189, 248, 0.12); font-weight: 700; }
  tr.warn td { background: rgba(245, 158, 11, 0.10); }
  tr.bad td { background: rgba(239, 68, 68, 0.10); }

  .callout-box {
    margin-top: auto; background: #0f172a; border-left: 4px solid #10b981;
    border-radius: 8px; padding: 13px 15px; font-size: 13px; line-height: 1.55; color: #cbd5e1;
  }
  .callout-box strong { color: #f8fafc; }
  .footer {
    margin-top: 12px; font-size: 12px; color: #64748b;
    display: flex; justify-content: space-between; border-top: 1px solid #1e293b; padding-top: 9px;
  }
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title">階段 4d：Basalt 0.7.1 本機硬體探針、小步換頁破紀錄與 DFlash 2 高預留搶救實測</div>
      <div class="subtitle">RTX 5060 Laptop 8GB (341 GB/s, PCIe 13.4 GB/s) + i7-13700HX + 32GB DDR5 (56 GB/s)｜全組統一 128K 滿窗・bench_runner + 30題高壓驗證</div>
    </div>
    <div class="badge">純無損 20K 首破 102 t/s ｜ DFlash 2 單題飆 189.3 t/s</div>
  </div>

  <div class="grid">
    <!-- LEFT CARD: 128K Apples-to-Apples Speed Evolution -->
    <div class="card">
      <div class="card-title">一、128K 同口徑真實速度躍升（bench_runner 滿窗實測，max=140 t/s）</div>
      <div class="card-sub">對比舊基線 S4J 與 4c 紀錄 B1，本輪靠探針抓出「adapt 1/12 + w11」與「DFlash 2 高預留 1152M」雙重突破</div>
      <div class="legend">
        <div class="leg-item"><span class="dot" style="background:#38bdf8"></span>Code 短輸入 Decode</div>
        <div class="leg-item"><span class="dot" style="background:#a78bfa"></span>Prose 中文 Decode</div>
        <div class="leg-item"><span class="dot" style="background:#34d399"></span>20K 實長 Decode (20,414 tok)</div>
        <div class="leg-item"><span class="dot" style="background:#fbbf24"></span>Q1 邏輯 / Q3 JSON</div>
      </div>

      <!-- S4J Old Baseline -->
      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">S4J 舊無損基線 (MTP resv 896, adapt 4/48, w10) <span class="tag-ok">0 超時</span></div>
          <div class="row-meta">20K 讀題 5,044 t/s ｜ 70°C / 102.5W ｜ 100/100</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code</div><div class="bar-track"><div class="bar-fill" style="width:62.9%;background:#38bdf8"></div></div><div class="bar-val">88.0 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">Prose</div><div class="bar-track"><div class="bar-fill" style="width:56.0%;background:#a78bfa"></div></div><div class="bar-val">78.4 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">20K實長</div><div class="bar-track"><div class="bar-fill" style="width:62.9%;background:#34d399"></div></div><div class="bar-val">88.0 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">Q1 / Q3</div><div class="bar-track"><div class="bar-fill" style="width:73.2%;background:#fbbf24"></div></div><div class="bar-val">102.5 / 88.1</div></div>
        </div>
      </div>

      <!-- B1 4c Record -->
      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">B1 階段 4c 無損壓顯存 (MTP resv 448, adapt 4/48, w10) <span class="tag-warn">緊繃 448M</span></div>
          <div class="row-meta">20K 讀題 5,262 t/s ｜ 70°C / 103.4W ｜ VRAM 7,642M</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code</div><div class="bar-track"><div class="bar-fill" style="width:70.6%;background:#38bdf8"></div></div><div class="bar-val">98.8 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">Prose</div><div class="bar-track"><div class="bar-fill" style="width:60.6%;background:#a78bfa"></div></div><div class="bar-val">84.9 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">20K實長</div><div class="bar-track"><div class="bar-fill" style="width:69.0%;background:#34d399"></div></div><div class="bar-val">96.6 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">Q1 / Q3</div><div class="bar-track"><div class="bar-fill" style="width:77.6%;background:#fbbf24"></div></div><div class="bar-val">108.7 / 93.7</div></div>
        </div>
      </div>

      <!-- D2 NEW LOSSLESS MTP RECORD -->
      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">🏆 D2 小步微調新王 (MTP resv 576, adapt 1/12, w11) <span class="tag-ok">0 超時｜省 1.6G RAM</span></div>
          <div class="row-meta">20K 讀題 5,294 t/s ｜ 70°C / 106.0W ｜ VRAM 7,515M ｜ 100/100</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code</div><div class="bar-track"><div class="bar-fill" style="width:70.4%;background:#38bdf8"></div></div><div class="bar-val">98.5 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">Prose</div><div class="bar-track"><div class="bar-fill" style="width:62.5%;background:#a78bfa"></div></div><div class="bar-val">87.5 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">20K實長</div><div class="bar-track"><div class="bar-fill" style="width:73.1%;background:#34d399"></div></div><div class="bar-val">102.3 t/s!</div></div>
          <div class="bar-line"><div class="bar-lbl">Q1 / Q3</div><div class="bar-track"><div class="bar-fill" style="width:80.1%;background:#fbbf24"></div></div><div class="bar-val">112.1 / 103.3</div></div>
        </div>
      </div>

      <!-- D4c DFLASH 2 HIGH-RESERVE RESCUE -->
      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">⚡ D4c 高預留 DFlash 2 (resv 1152, spec 5, adapt 64/64) <span class="tag-ok">短測 0 超時</span></div>
          <div class="row-meta">20K 讀題 5,948 t/s ｜ 68°C / 98.8W ｜ VRAM 僅 6,895M ｜ 100/100</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code</div><div class="bar-track"><div class="bar-fill" style="width:68.6%;background:#38bdf8"></div></div><div class="bar-val">96.0 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">Prose</div><div class="bar-track"><div class="bar-fill" style="width:58.0%;background:#a78bfa"></div></div><div class="bar-val">81.2 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">20K實長</div><div class="bar-track"><div class="bar-fill" style="width:81.9%;background:#34d399"></div></div><div class="bar-val">114.6 t/s!</div></div>
          <div class="bar-line"><div class="bar-lbl">Q1 / Q3</div><div class="bar-track"><div class="bar-fill" style="width:93.7%;background:#fbbf24"></div></div><div class="bar-val">131.2 / 101.7</div></div>
        </div>
      </div>

      <!-- D5 / D6 KV Disproof -->
      <div class="bar-group" style="margin-bottom:0">
        <div class="row-head">
          <div class="row-name">⛔ D5 / D6 實驗性 KV 證偽 (k8v4 / k8v5, resv 576) <span class="tag-bad">讀題掉 30%＋超時</span></div>
          <div class="row-meta">20K 讀題僅 3,704 / 3,726 t/s ｜ 智商 90 / 72 分 ｜ TO=3</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">k8v4</div><div class="bar-track"><div class="bar-fill" style="width:67.5%;background:#64748b"></div></div><div class="bar-val">94.5 / 83.5</div></div>
          <div class="bar-line"><div class="bar-lbl">k8v5</div><div class="bar-track"><div class="bar-fill" style="width:68.7%;background:#475569"></div></div><div class="bar-val">96.2 / 84.6</div></div>
        </div>
      </div>
    </div>

    <!-- RIGHT CARD: Hardware Probe + 30-Item Stress Table + Key Verdict -->
    <div class="card">
      <div class="card-title">二、basalt-probe 硬體底盤與 30 題高壓連續驗收總表</div>
      <div class="card-sub">絕不輕信短測！全部送進 30 題高難度連續推理（Math + Code + Tools + 中文，128K 滿窗）</div>

      <div class="hw-strip">
        <div class="hw-box">
          <div class="hw-k">RTX 5060 顯存頻寬</div>
          <div class="hw-v">341 GB/s</div>
        </div>
        <div class="hw-box">
          <div class="hw-k">PCIe Host→GPU 實測</div>
          <div class="hw-v" style="color:#fbbf24">13.4 GB/s</div>
        </div>
        <div class="hw-box">
          <div class="hw-k">DDR5-4800 實測頻寬</div>
          <div class="hw-v" style="color:#38bdf8">56 GB/s</div>
        </div>
      </div>

      <table>
        <thead>
          <tr>
            <th>30題編號</th>
            <th>配置重點 (全 128K)</th>
            <th>30題分數</th>
            <th>均速 / 單題峰</th>
            <th>總耗時</th>
            <th>超時</th>
            <th>VRAM / 溫耗</th>
          </tr>
        </thead>
        <tbody>
          <tr class="hl">
            <td>🏆 HB10</td>
            <td>MTP 日常新王<br><span style="font-weight:400;color:#94a3b8">resv 896, adapt 1/12, w11</span></td>
            <td>27/30<br><span style="font-size:11px;color:#34d399">90.0% (數8/8)</span></td>
            <td>107.5 t/s<br><span style="font-size:11px;color:#94a3b8">峰 124.3</span></td>
            <td>266.0s<br><span style="font-size:11px;color:#34d399">省 39.6s</span></td>
            <td><span class="tag-ok">0 次</span></td>
            <td>6,807M<br>68°C/105.9W</td>
          </tr>
          <tr class="hl2">
            <td>⚡ HB9</td>
            <td>DFlash 2 搶救版<br><span style="font-weight:400;color:#94a3b8">resv 1152, spec 5, 64/64</span></td>
            <td>25/30<br><span style="font-size:11px;color:#38bdf8">83.3% (連29題!)</span></td>
            <td>133.6 t/s<br><span style="font-size:11px;color:#fbbf24">峰 189.3!</span></td>
            <td>290.2s</td>
            <td><span class="tag-warn">僅 1 次</span></td>
            <td>6,893M<br>68°C/98.8W</td>
          </tr>
          <tr>
            <td>S4J (4b)</td>
            <td>舊日常基準<br><span style="font-weight:400;color:#94a3b8">resv 896, adapt 4/48, w10</span></td>
            <td>28/30<br><span style="font-size:11px;color:#94a3b8">93.3%</span></td>
            <td>105.1 t/s</td>
            <td>305.6s</td>
            <td><span class="tag-ok">0 次</span></td>
            <td>7,188M<br>73°C/112.3W</td>
          </tr>
          <tr class="warn">
            <td>HB8</td>
            <td>MTP 小步緊壓<br><span style="font-weight:400;color:#94a3b8">resv 576, adapt 1/12, w11</span></td>
            <td>23/30<br><span style="font-size:11px;color:#94a3b8">76.7%</span></td>
            <td>105.9 t/s<br><span style="font-size:11px;color:#94a3b8">峰 125.2</span></td>
            <td>266.3s</td>
            <td><span class="tag-warn">2 次</span></td>
            <td>7,129M<br>69°C/109.3W</td>
          </tr>
          <tr class="bad">
            <td>HB5 (4c)</td>
            <td>舊 DFlash 2 低預留<br><span style="font-weight:400;color:#94a3b8">resv 576, spec 5, 6/32</span></td>
            <td>21/30<br><span style="font-size:11px;color:#fca5a5">70.0%</span></td>
            <td>122.1 t/s<br><span style="font-size:11px;color:#94a3b8">峰 176.6</span></td>
            <td>358.9s</td>
            <td><span class="tag-bad">8 次</span></td>
            <td>7,468M<br>69°C/106.0W</td>
          </tr>
        </tbody>
      </table>

      <div class="callout-box">
        <strong>🔍 階段 4d 核心工程定論（100% 實測證據）：</strong><br>
        1. <strong>小步換頁 <code>adapt 1/12 + w11</code> 直接封神</strong>：配合筆電 13.4 GB/s PCIe，把 <code>resv=896</code> 無損主力（<strong>HB10</strong>）推上 <strong>107.5 t/s、27/30 (90%)、總耗時快 39.6s、零超時、降溫 5°C (68°C)、僅佔 6.8G VRAM</strong>！<br>
        2. <strong>DFlash 2 搶救大成功（超時狂降 87.5%：8→1）</strong>：拉高 <code>resv=1152 + adapt 64/64</code> 後連扛 <strong>29/30 題零失誤</strong>，單題衝破 <strong>189.3 t/s</strong>（6,442 tok 長題也飆 <strong>185.9 t/s</strong>）、僅 68°C/98.8W！僅第 30 題於 Layer 39 觸發 <code>v0.7.1</code> 已知 commit-kernel Bug（作者 12/08 已於 <code>main</code> 修復，靜待 <code>v0.7.2</code> 即滿血封頂）。<br>
        3. <strong>三大避坑實證</strong>：窄領域自學習專家榜（<code>zh_code_learned.prof</code>）遇到陌生題會令單層 CPU 過載超時（請用官方通用榜）；<code>k8v4/k8v5/nvfp4</code> 在 <code>v0.7.1</code> 讀題皆慢 30–50%，務必鎖定 <strong><code>kv=int8</code></strong>。
      </div>
    </div>
  </div>

  <div class="footer">
    <div>數據來源：<BENCH_DATA_ROOT>\05d_Basalt071深度探針與DFlash2搶救\raw\ (basalt_4d_summary.json &amp; basalt_4d_stress_summary.json)</div>
    <div>2026-12-08 ｜ 統一 128K 口徑 ｜ 全程開測/結測均驗證 GPU 空載歸零</div>
  </div>
</body>
</html>
"""

TMP_HTML.write_text(HTML, encoding="utf-8")
cmd = [
    EDGE_EXE,
    "--headless=new",
    "--disable-gpu",
    "--window-size=1920,1120",
    "--force-device-scale-factor=2",
    f"--screenshot={OUT_PNG}",
    TMP_HTML.as_uri(),
]
subprocess.run(cmd, check=True)
print("RENDERED:", OUT_PNG, OUT_PNG.stat().st_size, "bytes")
