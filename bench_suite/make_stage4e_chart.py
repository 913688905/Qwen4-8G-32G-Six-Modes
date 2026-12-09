#!/usr/bin/env python3
"""Render Stage 4e Strata 0.2.29 (0.1.77) Counter-Attack vs Basalt 0.7.1 Final Showdown Chart (HiDPI PNG via Edge)."""

from __future__ import annotations

import subprocess
from pathlib import Path

EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ\charts")
OUT_DIR.mkdir(parents=True, exist_ok=True)
OUT_PNG = OUT_DIR / "stage4e_strata0177_vs_basalt4d_showdown.png"
TMP_HTML = OUT_DIR / "_tmp_stage4e.html"

HTML = r"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="utf-8">
<style>
  * { box-sizing: border-box; margin: 0; padding: 0; }
  body {
    width: 1920px; height: 1140px; overflow: hidden;
    background: #0b1120; color: #f1f5f9;
    font-family: "Microsoft YaHei", "PingFang TC", "Segoe UI", sans-serif;
    padding: 30px 38px 22px 38px;
    display: flex; flex-direction: column; justify-content: space-between;
  }
  .header { display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1e293b; padding-bottom: 13px; gap: 16px; }
  .title { font-size: 27px; font-weight: 800; color: #f8fafc; letter-spacing: 0.2px; white-space: nowrap; }
  .subtitle { font-size: 14.5px; color: #94a3b8; margin-top: 5px; }
  .badge { background: linear-gradient(135deg, #2563eb, #059669); color: #fff; font-size: 13.5px; font-weight: 700; padding: 8px 14px; border-radius: 8px; white-space: nowrap; flex-shrink: 0; }
  .grid { display: grid; grid-template-columns: 1.06fr 0.94fr; gap: 22px; margin-top: 16px; flex: 1; }
  .card {
    background: #111827; border: 1px solid #1f2937; border-radius: 14px;
    padding: 18px 22px; display: flex; flex-direction: column;
  }
  .card-title { font-size: 19px; font-weight: 700; color: #38bdf8; margin-bottom: 4px; }
  .card-sub { font-size: 12.8px; color: #94a3b8; margin-bottom: 12px; }
  .legend { display: flex; gap: 16px; font-size: 12.2px; color: #cbd5e1; margin-bottom: 11px; flex-wrap: wrap; }
  .leg-item { display: flex; align-items: center; gap: 6px; }
  .dot { width: 12px; height: 12px; border-radius: 3px; display: inline-block; }

  .bar-group { margin-bottom: 12px; }
  .row-head { display: flex; justify-content: space-between; align-items: baseline; margin-bottom: 4px; }
  .row-name { font-size: 14px; font-weight: 700; color: #f8fafc; }
  .row-meta { font-size: 11.8px; color: #94a3b8; }
  .bars { display: flex; flex-direction: column; gap: 4px; }
  .bar-line { display: flex; align-items: center; gap: 8px; height: 16px; }
  .bar-lbl { width: 76px; font-size: 11.5px; color: #94a3b8; text-align: right; flex-shrink: 0; white-space: nowrap; }
  .bar-track { flex: 1; height: 14px; background: #1e293b; border-radius: 4px; overflow: hidden; }
  .bar-fill { height: 100%; border-radius: 4px; }
  .bar-val { width: 108px; font-size: 12px; font-weight: 700; color: #f8fafc; text-align: left; flex-shrink: 0; white-space: nowrap; }
  code { background: #1e293b; color: #7dd3fc; padding: 1px 5px; border-radius: 4px; font-family: "Consolas", "Microsoft YaHei", monospace; font-size: 11.8px; }

  .tag-win { display: inline-block; background: #064e3b; color: #34d399; font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }
  .tag-blue { display: inline-block; background: #1e3a8a; color: #93c5fd; font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }
  .tag-warn { display: inline-block; background: #78350f; color: #fbbf24; font-size: 11px; font-weight: 700; padding: 1px 6px; border-radius: 4px; margin-left: 5px; }

  .kpi-strip { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-bottom: 13px; }
  .kpi-box { background: #0f172a; border: 1px solid #1e293b; border-radius: 9px; padding: 10px 12px; }
  .kpi-k { font-size: 11.5px; color: #94a3b8; }
  .kpi-v { font-size: 18px; font-weight: 800; color: #34d399; margin-top: 2px; }
  .kpi-s { font-size: 11px; color: #94a3b8; margin-top: 2px; }

  table { width: 100%; border-collapse: collapse; font-size: 12.2px; margin-top: 4px; }
  th { background: #1e293b; color: #38bdf8; text-align: left; padding: 7px 6px; font-weight: 700; border-bottom: 1px solid #334155; white-space: nowrap; }
  td { padding: 7px 6px; border-bottom: 1px solid #1f2937; color: #e2e8f0; }
  tr.hl td { background: rgba(16, 185, 129, 0.14); font-weight: 700; }
  tr.hl2 td { background: rgba(56, 189, 248, 0.12); font-weight: 700; }
  tr.warn td { background: rgba(245, 158, 11, 0.10); }

  .callout-box {
    margin-top: auto; background: #0f172a; border-left: 4px solid #38bdf8;
    border-radius: 8px; padding: 12px 15px; font-size: 12.8px; line-height: 1.55; color: #cbd5e1;
  }
  .callout-box strong { color: #f8fafc; }
  .footer {
    margin-top: 11px; font-size: 12px; color: #64748b;
    display: flex; justify-content: space-between; border-top: 1px solid #1e293b; padding-top: 8px;
  }
</style>
</head>
<body>
  <div class="header">
    <div>
      <div class="title">階段 4e：Strata 0.2.29（0.1.77 + 阿里 1207 新 MTP + DFlash2 + GSQ-RCO）終極反擊戰 vs Basalt 0.7.1</div>
      <div class="subtitle">RTX 5060 Laptop 8GB + i7-13700HX + 32GB DDR5｜全組統一 128K 滿窗・KV int8・同口徑 bench_runner ＋ 權威 30 題高難度連測</div>
    </div>
    <div class="badge">Strata GSQ DFlash2 均速 134.8 t/s (0超時) ｜ Basalt 峰值 189.3 t/s</div>
  </div>

  <div class="grid">
    <!-- LEFT CARD: Evolution Bar Chart -->
    <div class="card">
      <div class="card-title">一、從基準到雙強對決：128K 世代演進對比（滿格 190 t/s）</div>
      <div class="card-sub">對比原始基準 P0_v0、Strata 三代演化（0.1.74 → 0.1.75.1 → 0.1.77）與 Basalt 0.7.1（4d 壓榨版）</div>
      <div class="legend">
        <div class="leg-item"><span class="dot" style="background:#38bdf8"></span>Code 短測 Decode</div>
        <div class="leg-item"><span class="dot" style="background:#a78bfa"></span>Prose 中文 Decode</div>
        <div class="leg-item"><span class="dot" style="background:#34d399"></span>30題硬核總均速</div>
        <div class="leg-item"><span class="dot" style="background:#fbbf24"></span>30題單題峰值</div>
      </div>

      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">P0_v0 原始基準 (Strata 0.1.74｜UD-IQ3_XXS 64K)</div>
          <div class="row-meta">優化起點 ｜ 鵜鶘 79.1 t/s ｜ 76°C</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code/Prose</div><div class="bar-track"><div class="bar-fill" style="width:36.8%;background:#38bdf8"></div></div><div class="bar-val">69.9 / 62.7</div></div>
        </div>
      </div>

      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">舊 Strata 0.1.75.1｜UD-IQ3_XXS 日常檔 (E2E)</div>
          <div class="row-meta">30題 86.2% ｜ 剩 ~6.5G RAM ｜ 72°C / 105W</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code/Prose</div><div class="bar-track"><div class="bar-fill" style="width:47.6%;background:#38bdf8"></div></div><div class="bar-val">90.5 / 84.3</div></div>
          <div class="bar-line"><div class="bar-lbl">30題均/峰</div><div class="bar-track"><div class="bar-fill" style="width:49.1%;background:#34d399"></div></div><div class="bar-val">93.3 / 108.9</div></div>
        </div>
      </div>

      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">舊 Strata 0.1.75.1｜UD-IQ4_XS 4-bit 破牆 (E2B)</div>
          <div class="row-meta">30題 89.7% ｜ 0 blobs ｜ 73°C / 115W</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code/Prose</div><div class="bar-track"><div class="bar-fill" style="width:50.9%;background:#38bdf8"></div></div><div class="bar-val">96.8 / 90.7</div></div>
          <div class="bar-line"><div class="bar-lbl">30題均/峰</div><div class="bar-track"><div class="bar-fill" style="width:52.9%;background:#34d399"></div></div><div class="bar-val">100.6 / 116.8</div></div>
        </div>
      </div>

      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">新 Strata 0.1.77｜GSQ-RCO-IQ3_XXS + 1207 新 MTP (S77_C) <span class="tag-blue">散文王・剩2G VRAM</span></div>
          <div class="row-meta">VRAM 6,173 MiB ｜ 剩 7.7G RAM ｜ 0 blobs ｜ 70°C / 106W</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code</div><div class="bar-track"><div class="bar-fill" style="width:56.7%;background:#38bdf8"></div></div><div class="bar-val">107.7 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">Prose中文</div><div class="bar-track"><div class="bar-fill" style="width:48.7%;background:#a78bfa"></div></div><div class="bar-val">92.5 t/s (冠軍)</div></div>
        </div>
      </div>

      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">新 Strata 0.1.77｜UD-IQ4_XS + DFlash2 (HB12) <span class="tag-win">0 超時</span></div>
          <div class="row-meta">VRAM 6,499 MiB ｜ 30題 25/30 (83.3%) ｜ 69°C / 99.7W</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code</div><div class="bar-track"><div class="bar-fill" style="width:60.6%;background:#38bdf8"></div></div><div class="bar-val">115.1 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">30題總均速</div><div class="bar-track"><div class="bar-fill" style="width:69.2%;background:#34d399"></div></div><div class="bar-val">131.5 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">單題峰值</div><div class="bar-track"><div class="bar-fill" style="width:88.0%;background:#fbbf24"></div></div><div class="bar-val">167.2 t/s</div></div>
        </div>
      </div>

      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">🏆 新 Strata 0.1.77｜GSQ-RCO-IQ3_XXS + DFlash2 (HB11) <span class="tag-win">全場均速第1・0超時</span></div>
          <div class="row-meta">VRAM 6,497 MiB ｜ 剩 7.74G RAM ｜ 總耗時 214.1s ｜ 71°C</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">Code</div><div class="bar-track"><div class="bar-fill" style="width:66.7%;background:#38bdf8"></div></div><div class="bar-val">126.8 t/s (冠軍)</div></div>
          <div class="bar-line"><div class="bar-lbl">30題總均速</div><div class="bar-track"><div class="bar-fill" style="width:70.9%;background:#34d399"></div></div><div class="bar-val">134.8 t/s (冠軍)</div></div>
          <div class="bar-line"><div class="bar-lbl">單題峰值</div><div class="bar-track"><div class="bar-fill" style="width:89.3%;background:#fbbf24"></div></div><div class="bar-val">169.7 t/s</div></div>
        </div>
      </div>

      <div class="bar-group">
        <div class="row-head">
          <div class="row-name">👑 Basalt 0.7.1｜NVFP4 + MTP 小步換頁 (HB10) <span class="tag-blue">最高智商 90%</span></div>
          <div class="row-meta">20K讀題 5,294 (2.3×) ｜ 30題 27/30 ｜ 68°C / 105.9W</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">30題總均速</div><div class="bar-track"><div class="bar-fill" style="width:56.6%;background:#34d399"></div></div><div class="bar-val">107.5 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">單題峰值</div><div class="bar-track"><div class="bar-fill" style="width:65.4%;background:#fbbf24"></div></div><div class="bar-val">124.3 t/s</div></div>
        </div>
      </div>

      <div class="bar-group" style="margin-bottom:0">
        <div class="row-head">
          <div class="row-name">⚡ Basalt 0.7.1｜NVFP4 + DFlash2 高預留 (HB9) <span class="tag-warn">單題峰值冠軍・1次TO</span></div>
          <div class="row-meta">20K讀題 5,948 (2.6×) ｜ M03 連跑 6442tok @ 185.9 ｜ 68°C</div>
        </div>
        <div class="bars">
          <div class="bar-line"><div class="bar-lbl">30題總均速</div><div class="bar-track"><div class="bar-fill" style="width:70.3%;background:#34d399"></div></div><div class="bar-val">133.6 t/s</div></div>
          <div class="bar-line"><div class="bar-lbl">單題峰值</div><div class="bar-track"><div class="bar-fill" style="width:99.6%;background:#fbbf24"></div></div><div class="bar-val">189.3 t/s (冠軍)</div></div>
        </div>
      </div>
    </div>

    <!-- RIGHT CARD: 30-Item Leaderboard & Key Breakthroughs -->
    <div class="card">
      <div class="card-title">二、權威 30 題高難度硬核連測總排行（全 128K 同場）</div>
      <div class="card-sub">涵蓋數學(8) / 程式碼(8) / Agent 工具調用(7) / 中文推理(7)，Greedy temp=0.0 實打實硬剛</div>

      <div class="kpi-strip">
        <div class="kpi-box">
          <div class="kpi-k">零超時均速＆耗時王</div>
          <div class="kpi-v">134.8 t/s</div>
          <div class="kpi-s">Strata GSQ DFlash2｜214.1s｜0 TO</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-k">單題爆發＆讀題天花板</div>
          <div class="kpi-v" style="color:#fbbf24">189.3 t/s</div>
          <div class="kpi-s">Basalt DFlash2｜20K讀題 5,948</div>
        </div>
        <div class="kpi-box">
          <div class="kpi-k">30 題最高智商紀錄</div>
          <div class="kpi-v" style="color:#38bdf8">27/30 (90%)</div>
          <div class="kpi-s">Basalt HB10 MTP｜Math 100%</div>
        </div>
      </div>

      <table>
        <thead>
          <tr>
            <th>方案 (全 128K)</th>
            <th>均速/峰值</th>
            <th>總耗時</th>
            <th>總分</th>
            <th>M / C / T / Z</th>
            <th>超時</th>
            <th>顯存 / 餘RAM</th>
            <th>溫/功耗</th>
          </tr>
        </thead>
        <tbody>
          <tr class="hl">
            <td>HB11 Strata GSQ+DF2</td>
            <td>134.8 / 169.7</td>
            <td>214.1s</td>
            <td>25/30 (83%)</td>
            <td>88/75/100/71</td>
            <td>0</td>
            <td>6497M / 7.7G</td>
            <td>71°C/138W*</td>
          </tr>
          <tr class="hl2">
            <td>HB12 Strata IQ4+DF2</td>
            <td>131.5 / 167.2</td>
            <td>217.8s</td>
            <td>25/30 (83%)</td>
            <td>100/50/100/86</td>
            <td>0</td>
            <td>6499M / 3.5G</td>
            <td>69°C/100W</td>
          </tr>
          <tr class="warn">
            <td>HB9 Basalt NVFP4+DF2</td>
            <td>133.6 / 189.3</td>
            <td>278.5s</td>
            <td>25/30 (83%)</td>
            <td>100/88/71/71</td>
            <td>1 (Z07)</td>
            <td>6895M / 3.5G</td>
            <td>68°C/99W</td>
          </tr>
          <tr class="hl2">
            <td>HB10 Basalt NVFP4+MTP</td>
            <td>107.5 / 124.3</td>
            <td>266.0s</td>
            <td>27/30 (90%)</td>
            <td>100/88/86/86</td>
            <td>0*</td>
            <td>6807M / 3.5G</td>
            <td>68°C/106W</td>
          </tr>
          <tr>
            <td>HB1 舊0.1.75.1 IQ4+MTP</td>
            <td>100.6 / 116.8</td>
            <td>297.0s</td>
            <td>26/29 (90%)</td>
            <td>100/88/86/83</td>
            <td>0</td>
            <td>6831M / 3.5G</td>
            <td>73°C/115W</td>
          </tr>
          <tr>
            <td>HB2 舊0.1.75.1 IQ3+MTP</td>
            <td>93.3 / 108.9</td>
            <td>322.0s</td>
            <td>25/29 (86%)</td>
            <td>100/75/86/83</td>
            <td>0</td>
            <td>6465M / 6.5G</td>
            <td>72°C/105W</td>
          </tr>
        </tbody>
      </table>

      <div style="margin-top:12px; font-size:12px; color:#94a3b8; line-height:1.45;">
        *註：<code>HB11</code> 僅在長代碼單題瞬時峰值 138W，多數題目落於 80–102W；<code>HB10</code> 30 題連測 0 超時，但在 4.6K token 單次高思考鵜鶘測試中仍偶發 <code>v0.7.1</code> 已知 <code>layer 38</code> 驗證超時（待 <code>v0.7.2</code> 根治）。
      </div>

      <div class="callout-box" style="margin-top:14px">
        <strong>🎯 階段 4e 四大核心結論（模式 1 / 2 / 3 正式拍板）：</strong><br>
        1. <strong>Strata 0.2.29 (0.1.77) 成功反殺</strong>：<code>GSQ-RCO-IQ3_XXS</code>（15.5 GB，全專家僅 11.28 GiB）配上官方 <code>DFlash2</code>（<code>conf 0.50</code>，比預設 <code>0.35</code> 快 +21.5 t/s）與 <code>--adapt-async 1</code>，GPU 命中率飆到 <strong>84.4%–88.8%</strong>，30 題均速 <strong>134.8 t/s</strong> 勇奪全場第一，<strong>0 超時</strong>、工具調用 <strong>100%</strong>、還留 <strong>7.7G RAM + 1.65G+ VRAM</strong>！<br>
        2. <strong>模式 1（日常多工標準）</strong>：直接升級為 <strong>Strata 0.1.77 GSQ-RCO + DFlash2（極速日常）</strong> 或 <strong>1207 新 MTP（散文 92.5 t/s・剩 2G 顯存）</strong>，比舊版日常暴漲 <strong>+44.5%</strong>！<br>
        3. <strong>模式 2（純淨高智商標準）</strong>：<strong>Basalt 0.7.1 NVFP4 + MTP (HB10)</strong> 仍穩坐 <strong>30 題 90% 智商＋20K 讀題 5,294 t/s（2.34× Strata）</strong>王座。<br>
        4. <strong>模式 3（極限模式雙冠並立）</strong>：<strong>零超時實戰極限</strong>選 <code>Strata 0.1.77 GSQ+DF2</code>（均速 134.8 / 214s）；<strong>單題峰值＋20K讀題極限</strong>選 <code>Basalt 0.7.1 DF2</code>（189.3 峰值 / M03 持續 35s @ 185.9 / 讀題 5,948），待 <code>Basalt v0.7.2</code> 發版即解鎖完全體！
      </div>
    </div>
  </div>

  <div class="footer">
    <span>測試機器：RTX 5060 Laptop 8GB (sm_120, CUDA 13.0) + i7-13700HX + 32GB DDR5-4800 ｜ 報告目錄：<BENCH_DATA_ROOT>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ\</span>
    <span>2026-12-08 ｜ 100% 本機實測無造假數據</span>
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
    "--window-size=1920,1140",
    "--force-device-scale-factor=1",
    "--hide-scrollbars",
    TMP_HTML.as_uri(),
]
subprocess.run(cmd, check=True)
print("Rendered:", OUT_PNG, "size=", OUT_PNG.stat().st_size, "bytes")
