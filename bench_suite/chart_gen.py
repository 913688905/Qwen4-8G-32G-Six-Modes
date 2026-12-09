#!/usr/bin/env python3
"""Studio-grade Chinese benchmark dashboard & A/B comparison chart renderer.
Uses headless Microsoft Edge (HTML/CSS/SVG -> PNG) for razor-sharp Chinese typography
and zero matplotlib font glitches — directly ready for Bilibili video overlays.
"""

from __future__ import annotations

import argparse
import html
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from PIL import Image

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def render_html_to_png(html_str: str, out_png: Path, width: int = 1600, height: int = 940) -> None:
    out_png.parent.mkdir(parents=True, exist_ok=True)
    tmp_html = out_png.with_suffix(".tmp.html")
    tmp_html.write_text(html_str, encoding="utf-8")
    cmd = [
        EDGE_EXE,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        f"--window-size={width},{height}",
        "--force-device-scale-factor=1.5",
        f"--screenshot={out_png}",
        tmp_html.as_uri(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    tmp_html.unlink(missing_ok=True)


def _bar_svg(items: list[tuple[str, float, str, str]], max_val: float, unit: str = "") -> str:
    """Horizontal sleek bar chart SVG."""
    h = 36 + len(items) * 56
    max_v = max(max_val, 1.0)
    rows = []
    for idx, (label, val, color, extra) in enumerate(items):
        y = 18 + idx * 56
        w = max(4.0, (val / max_v) * 390.0)
        rows.append(
            f'<text x="0" y="{y+16}" fill="#cbd5e1" font-size="15" font-weight="600">{html.escape(label)}</text>'
            f'<rect x="175" y="{y}" width="390" height="24" rx="6" fill="#1e293b"/>'
            f'<rect x="175" y="{y}" width="{w:.1f}" height="24" rx="6" fill="{color}"/>'
            f'<text x="{175 + w + 10:.1f}" y="{y+17}" fill="#f8fafc" font-size="15" font-weight="700">{val:g}{html.escape(unit)}</text>'
            + (f'<text x="175" y="{y+41}" fill="#94a3b8" font-size="12">{html.escape(extra)}</text>' if extra else "")
        )
    return f'<svg viewBox="0 0 680 {h}" width="100%" height="{h}" xmlns="http://www.w3.org/2000/svg">{"".join(rows)}</svg>'


def make_single_dashboard(bench_json: Path, out_png: Path) -> None:
    d = json.loads(bench_json.read_text(encoding="utf-8"))
    m = d["meta"]
    s = d["summary"]
    st = d.get("startup", {})

    decode_items = [
        ("程式碼生成 Decode", float(s.get("code_decode_tps") or 0), "#38bdf8",
         f"MTP 接受率: {s.get('code_draft_accept_pct', '—')}% | GPU 命中率: {s.get('gpu_cache_hit_pct', '—')}%"),
        ("中文小說 Decode", float(s.get("prose_decode_tps") or 0), "#818cf8",
         f"MTP 接受率: {s.get('prose_draft_accept_pct', '—')}%"),
    ]
    if s.get("pelican_ok") is not None:
        decode_items.append((
            "鵜鶘 SVG Decode", float(s.get("pelican_tps") or 0), "#34d399",
            f"總耗時: {s.get('pelican_s', '—')} s | 生成成功: {'是' if s.get('pelican_ok') else '否'}",
        ))
    decode_svg = _bar_svg(
        decode_items,
        max_val=max(100.0, float(s.get("code_decode_tps") or 0) * 1.15),
        unit=" tok/s",
    )

    prefill_max = max(2200.0, float(s.get("prefill_4k_tps") or 0) * 1.15, float(s.get("prefill_16k_tps") or 0) * 1.15)
    prefill_svg = _bar_svg(
        [
            ("4K 長度 Prefill", float(s.get("prefill_4k_tps") or 0), "#fbbf24", "4K 檔案讀題與精準撈針"),
            ("16K 長度 Prefill", float(s.get("prefill_16k_tps") or 0), "#f97316", "16K 編年史跨段伏筆讀題"),
        ],
        max_val=prefill_max,
        unit=" tok/s",
    )

    intel_svg = _bar_svg(
        [
            ("Q1 邏輯與組合數學", float(s.get("intel_q1_logic") or 0), "#38bdf8", "五人排班唯一解 + 1~100 整除計數總和"),
            ("Q2 程式除錯與單測", float(s.get("intel_q2_debug") or 0), "#a78bfa", "3 個隱蔽 Bug 定位 + 自動化 Python 單測通過"),
            ("Q3 嚴格工具 JSON", float(s.get("intel_q3_tool_json") or 0), "#34d399", "0 廢話純 JSON Schema + 約束排除項"),
            ("Q4 16K 大海撈針", float(s.get("intel_q4_niah") or 0), "#fb7185", "跨段伏筆計算 120 + 兩處口供矛盾 + 零拒答"),
        ],
        max_val=25.0,
        unit=" / 25",
    )

    kv_desc = m["kv_label"]
    if st.get("kv_ram_gib") is not None:
        kv_desc += f" (RAM {st['kv_ram_gib']} GiB)"
    slots = st.get("gpu_expert_slots", "—")
    res_ram = st.get("resident_ram_gib", "—")
    mtp_mib = st.get("mtp_vram_mib", "—")
    workers = st.get("pool_workers", "—")
    ssd_blobs = s.get("inference_file_blobs", 0)
    ssd_mb = s.get("inference_os_disk_read_mb", 0)

    page = f"""<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8"><style>
* {{ box-sizing: border-box; font-family: "Microsoft YaHei", "Segoe UI", sans-serif; }}
body {{ margin: 0; padding: 28px 34px; width: 1600px; height: 940px; background: #0b1120; color: #f8fafc; }}
.header {{ display: flex; justify-content: space-between; align-items: flex-end; border-bottom: 2px solid #1e293b; padding-bottom: 14px; margin-bottom: 20px; }}
.title {{ font-size: 30px; font-weight: 800; letter-spacing: 0.5px; color: #f8fafc; }}
.sub {{ font-size: 15px; color: #94a3b8; margin-top: 6px; }}
.badge {{ background: #0ea5e922; border: 1px solid #38bdf8; color: #38bdf8; padding: 6px 14px; border-radius: 999px; font-size: 14px; font-weight: 700; }}
.kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 16px; margin-bottom: 20px; }}
.kpi {{ background: #111827; border: 1px solid #1f2937; border-top: 3px solid var(--acc); border-radius: 12px; padding: 16px 20px; }}
.kpi-label {{ font-size: 14px; color: #94a3b8; }}
.kpi-val {{ font-size: 34px; font-weight: 800; color: #f8fafc; margin: 6px 0 4px; }}
.kpi-sub {{ font-size: 13px; color: #cbd5e1; }}
.grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }}
.card {{ background: #111827; border: 1px solid #1f2937; border-radius: 14px; padding: 18px 22px; }}
.card h2 {{ margin: 0 0 12px; font-size: 18px; color: #e2e8f0; border-left: 4px solid #38bdf8; padding-left: 10px; }}
.specs {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin-top: 12px; }}
.spec {{ background: #0f172a; border: 1px solid #1e293b; border-radius: 8px; padding: 10px 12px; }}
.spec .k {{ font-size: 12px; color: #94a3b8; }}
.spec .v {{ font-size: 16px; font-weight: 700; color: #f1f5f9; margin-top: 3px; }}
.footer {{ margin-top: 16px; font-size: 13px; color: #64748b; display: flex; justify-content: space-between; }}
</style></head><body>
<div class="header">
  <div>
    <div class="title">{html.escape(m['run_id'])} ｜ {html.escape(m['title'])}</div>
    <div class="sub">硬體：RTX 5060 Laptop 8GB (sm_120) + i7-13700HX + 32GB DDR5-4800 ｜ 引擎：{html.escape(m['engine_label'])} ｜ 量化：{html.escape(m['quant_label'])} ({html.escape(m['draft_label'])})</div>
  </div>
  <div class="badge">上下文 {html.escape(m['context_label'])} ｜ KV {html.escape(m['kv_label'])}</div>
</div>

<div class="kpis">
  <div class="kpi" style="--acc:#38bdf8;">
    <div class="kpi-label">程式碼 Decode 生成速度</div>
    <div class="kpi-val">{s.get('code_decode_tps', '—')} <span style="font-size:16px;color:#94a3b8">tok/s</span></div>
    <div class="kpi-sub">中文小說 {s.get('prose_decode_tps', '—')} tok/s ｜ MTP 接受 {s.get('code_draft_accept_pct', '—')}%</div>
  </div>
  <div class="kpi" style="--acc:#f97316;">
    <div class="kpi-label">16K 長文 Prefill 讀題速度</div>
    <div class="kpi-val">{s.get('prefill_16k_tps', '—')} <span style="font-size:16px;color:#94a3b8">tok/s</span></div>
    <div class="kpi-sub">4K Prefill {s.get('prefill_4k_tps', '—')} tok/s ｜ 冷載入 {m.get('cold_load_s', '—')}s</div>
  </div>
  <div class="kpi" style="--acc:#34d399;">
    <div class="kpi-label">統一標準智力評分</div>
    <div class="kpi-val">{s.get('intel_total_score', '—')} <span style="font-size:16px;color:#94a3b8">/ 100</span></div>
    <div class="kpi-sub">邏輯 {s.get('intel_q1_logic')} ｜ 除錯 {s.get('intel_q2_debug')} ｜ JSON {s.get('intel_q3_tool_json')} ｜ 撈針 {s.get('intel_q4_niah')}</div>
  </div>
  <div class="kpi" style="--acc:#a78bfa;">
    <div class="kpi-label">顯存峰值 ／ 系統記憶體餘量</div>
    <div class="kpi-val">{s.get('peak_vram_mib', '—')} <span style="font-size:16px;color:#94a3b8">MiB</span></div>
    <div class="kpi-sub">可用 RAM 最低 {s.get('min_ram_avail_gib', '—')} GiB ｜ 專家讀盤 {ssd_blobs} blobs (PLE按需 {ssd_mb} MB)</div>
  </div>
</div>

<div class="grid">
  <div class="card">
    <h2>推理吞吐速度（Decode &amp; Prefill）</h2>
    {decode_svg}
    <div style="height:10px"></div>
    {prefill_svg}
  </div>
  <div class="card">
    <h2>標準智力四維拆解 &amp; 系統資源監控</h2>
    {intel_svg}
    <div class="specs">
      <div class="spec"><div class="k">GPU 專家常駐槽位</div><div class="v">{slots} slots</div></div>
      <div class="spec"><div class="k">常駐 RAM 專家頁鎖</div><div class="v">{res_ram} GiB</div></div>
      <div class="spec"><div class="k">KV 快取配置</div><div class="v" style="font-size:14px">{html.escape(kv_desc)}</div></div>
      <div class="spec"><div class="k">MTP 草稿顯存</div><div class="v">{mtp_mib} MiB</div></div>
      <div class="spec"><div class="k">CPU Pool Workers</div><div class="v">{workers} threads</div></div>
      <div class="spec"><div class="k">GPU 最高溫度 / 功耗</div><div class="v">{s.get('peak_temp_c','—')}°C / {s.get('peak_power_w','—')}W</div></div>
    </div>
  </div>
</div>
<div class="footer">
  <span>測試時間：{html.escape(m['timestamp'])} ｜ 統一基準題庫 v1.0</span>
  <span><BENCH_DATA_ROOT>\\</span>
</div>
</body></html>"""
    render_html_to_png(page, out_png, width=1600, height=940)


def make_ab_comparison(json_paths: list[Path], out_png: Path, title: str, subtitle: str) -> None:
    runs = [json.loads(p.read_text(encoding="utf-8")) for p in json_paths]
    palette = ["#64748b", "#38bdf8", "#34d399", "#fbbf24", "#a78bfa", "#fb7185"]

    def grouped_svg(metric_key: str, label: str, max_floor: float, unit: str) -> str:
        vals = [float(r["summary"].get(metric_key) or 0) for r in runs]
        mv = max([max_floor] + [v * 1.18 for v in vals])
        h = 30 + len(runs) * 44
        base = vals[0] if vals and vals[0] > 0 else None
        rows = []
        for i, (r, v) in enumerate(zip(runs, vals)):
            y = 10 + i * 44
            w = max(4.0, (v / mv) * 350.0)
            col = palette[i % len(palette)]
            delta = ""
            if i > 0 and base:
                pct = (v - base) / base * 100.0
                sign = "+" if pct >= 0 else ""
                delta = f" ({sign}{pct:.1f}%)"
            nm = r["meta"]["title"]
            rows.append(
                f'<text x="0" y="{y+18}" fill="#cbd5e1" font-size="14" font-weight="600">{html.escape(nm[:20])}</text>'
                f'<rect x="200" y="{y+2}" width="350" height="24" rx="5" fill="#1e293b"/>'
                f'<rect x="200" y="{y+2}" width="{w:.1f}" height="24" rx="5" fill="{col}"/>'
                f'<text x="{200+w+8:.1f}" y="{y+19}" fill="#f8fafc" font-size="14" font-weight="700">{v:g}{unit}{delta}</text>'
            )
        return f'<div class="subchart"><h3>{html.escape(label)}</h3><svg viewBox="0 0 700 {h}" width="100%" height="{h}" xmlns="http://www.w3.org/2000/svg">{"".join(rows)}</svg></div>'

    table_rows = []
    for i, r in enumerate(runs):
        m = r["meta"]
        s = r["summary"]
        st = r.get("startup", {})
        col = palette[i % len(palette)]
        temps = [t.get("gpu_peak_temp_c", 0) for t in r.get("tests", {}).values()]
        pwrs = [t.get("gpu_peak_power_w", 0.0) for t in r.get("tests", {}).values()]
        t_max = max(temps) if temps else s.get("peak_temp_c", "—")
        p_max = max(pwrs) if pwrs else s.get("peak_power_w", "—")
        table_rows.append(
            f"<tr>"
            f"<td><span class='dot' style='background:{col}'></span>{html.escape(m['run_id'])}</td>"
            f"<td>{html.escape(m['title'])}</td>"
            f"<td>{html.escape(m['quant_label'])}</td>"
            f"<td>{html.escape(m['context_label'])} / {html.escape(m['kv_label'])}</td>"
            f"<td><b>{s.get('code_decode_tps','—')}</b> / {s.get('prose_decode_tps','—')}</td>"
            f"<td><b>{s.get('prefill_16k_tps','—')}</b></td>"
            f"<td>{s.get('code_draft_accept_pct','—')}%</td>"
            f"<td><b>{s.get('intel_total_score','—')}/100</b></td>"
            f"<td>{s.get('peak_vram_mib','—')} MiB / 留{s.get('min_ram_avail_gib','—')}G</td>"
            f"<td><b>{t_max}°C</b> / {p_max}W</td>"
            f"<td>{st.get('gpu_expert_slots','—')}</td>"
            f"</tr>"
        )

    page = f"""<!DOCTYPE html>
<html lang="zh-Hant"><head><meta charset="utf-8"><style>
* {{ box-sizing: border-box; font-family: "Microsoft YaHei", "Segoe UI", sans-serif; }}
body {{ margin: 0; padding: 26px 32px; width: 1600px; height: 980px; background: #0b1120; color: #f8fafc; }}
.header {{ border-bottom: 2px solid #1e293b; padding-bottom: 12px; margin-bottom: 18px; }}
.title {{ font-size: 28px; font-weight: 800; }}
.sub {{ font-size: 14px; color: #94a3b8; margin-top: 5px; }}
.grid {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; margin-bottom: 18px; }}
.subchart {{ background: #111827; border: 1px solid #1f2937; border-radius: 12px; padding: 14px 18px; }}
.subchart h3 {{ margin: 0 0 8px; font-size: 16px; color: #e2e8f0; border-left: 4px solid #38bdf8; padding-left: 8px; }}
table {{ width: 100%; border-collapse: collapse; background: #111827; border-radius: 12px; overflow: hidden; font-size: 13.5px; }}
th {{ background: #1e293b; color: #cbd5e1; text-align: left; padding: 10px 12px; font-weight: 700; }}
td {{ padding: 9px 12px; border-top: 1px solid #1f2937; color: #e2e8f0; }}
.dot {{ display: inline-block; width: 10px; height: 10px; border-radius: 50%; margin-right: 6px; }}
</style></head><body>
<div class="header">
  <div class="title">{html.escape(title)}</div>
  <div class="sub">{html.escape(subtitle)}</div>
</div>
<div class="grid">
  {grouped_svg('code_decode_tps', '程式碼生成速度 Code Decode (tok/s)', 90, ' t/s')}
  {grouped_svg('prose_decode_tps', '中文小說速度 Prose Decode (tok/s)', 80, ' t/s')}
  {grouped_svg('prefill_16k_tps', '16K 長文讀題速度 Prefill (tok/s)', 2200, ' t/s')}
  {grouped_svg('intel_total_score', '統一標準智力總分 (滿分 100)', 100, ' 分')}
</div>
<table>
  <thead><tr>
    <th>組別 ID</th><th>說明</th><th>量化</th><th>上下文 / KV</th><th>Code / Prose t/s</th><th>16K Prefill</th><th>MTP 接受率</th><th>智力分</th><th>峰值顯存 / RAM 餘量</th><th>GPU 溫/功耗</th><th>GPU 槽位</th>
  </tr></thead>
  <tbody>{"".join(table_rows)}</tbody>
</table>
</body></html>"""
    render_html_to_png(page, out_png, width=1600, height=980)


def stitch_pelicans(card_paths: list[Path], out_png: Path) -> None:
    imgs = [Image.open(p).convert("RGB") for p in card_paths if p.exists()]
    if not imgs:
        return
    pad = 24
    w = sum(im.width for im in imgs) + pad * (len(imgs) + 1)
    h = max(im.height for im in imgs) + pad * 2
    canvas = Image.new("RGB", (w, h), (11, 17, 32))
    x = pad
    for im in imgs:
        canvas.paste(im, (x, pad))
        x += im.width + pad
    out_png.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_png)


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)

    p1 = sub.add_parser("single")
    p1.add_argument("--json", required=True)
    p1.add_argument("--out", required=True)

    p2 = sub.add_parser("compare")
    p2.add_argument("--jsons", nargs="+", required=True)
    p2.add_argument("--out", required=True)
    p2.add_argument("--title", required=True)
    p2.add_argument("--subtitle", default="RTX 5060 Laptop 8GB + i7-13700HX + 32GB DDR5-4800")

    p3 = sub.add_parser("pelicans")
    p3.add_argument("--cards", nargs="+", required=True)
    p3.add_argument("--out", required=True)

    args = ap.parse_args()
    if args.cmd == "single":
        make_single_dashboard(Path(args.json), Path(args.out))
    elif args.cmd == "compare":
        make_ab_comparison([Path(x) for x in args.jsons], Path(args.out), args.title, args.subtitle)
    elif args.cmd == "pelicans":
        stitch_pelicans([Path(x) for x in args.cards], Path(args.out))
    print("OK:", args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
