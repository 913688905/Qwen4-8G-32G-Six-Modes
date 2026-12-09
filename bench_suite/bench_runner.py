#!/usr/bin/env python3
"""Standardized Qwen4-35B-A3B benchmark, telemetry, intelligence & Pelican SVG suite.

Run with Strata's bundled Python (which includes psutil, requests, pillow, numpy):
  <USER_PROFILE>\\AppData\\Local\\Strata\\terminal\\current\\python\\python.exe bench_runner.py ...
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import psutil
import requests
from PIL import Image, ImageDraw, ImageFont

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

EDGE_EXE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
PELICAN_GALLERY_DIR = Path(r"<BENCH_DATA_ROOT>\07_鵜鶘測試合集_影片對比專用")

NO_PROXY = {"http": None, "https": None}

# ---------------------------------------------------------------------------
# Hardware & process telemetry helpers
# ---------------------------------------------------------------------------

def sample_gpu() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total,memory.free,temperature.gpu,power.draw,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "vram_used_mib": int(float(parts[0])),
            "vram_total_mib": int(float(parts[1])),
            "vram_free_mib": int(float(parts[2])),
            "temp_c": int(float(parts[3])),
            "power_w": float(parts[4]),
            "gpu_util_pct": int(float(parts[5])),
        }
    except Exception as e:
        return {"error": str(e)}


def sample_ram_and_engine(engine_names=("strata.exe", "strata-q4-lite.exe", "basalt.exe")) -> dict[str, Any]:
    vm = psutil.virtual_memory()
    proc_rss_mib = 0.0
    proc_read_bytes = 0
    proc_write_bytes = 0
    pids = []
    for p in psutil.process_iter(["pid", "name"]):
        try:
            name = (p.info["name"] or "").lower()
            if name in engine_names:
                mi = p.memory_info()
                io = p.io_counters()
                proc_rss_mib += mi.rss / (1024 ** 2)
                proc_read_bytes += io.read_bytes
                proc_write_bytes += io.write_bytes
                pids.append(p.pid)
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return {
        "ram_total_gib": round(vm.total / (1024 ** 3), 2),
        "ram_used_gib": round(vm.used / (1024 ** 3), 2),
        "ram_avail_gib": round(vm.available / (1024 ** 3), 2),
        "ram_percent": vm.percent,
        "engine_pids": pids,
        "engine_rss_mib": round(proc_rss_mib, 1),
        "engine_io_read_bytes": proc_read_bytes,
        "engine_io_write_bytes": proc_write_bytes,
    }


def read_log_slice(log_path: Path | None, offset: int) -> tuple[str, int]:
    if not log_path or not log_path.exists():
        return "", offset
    data = log_path.read_bytes()
    if len(data) < offset:
        offset = 0
    chunk = data[offset:].decode("utf-8", errors="replace")
    return chunk, len(data)


def parse_engine_startup_log(text: str) -> dict[str, Any]:
    info: dict[str, Any] = {}
    m = re.search(r"session is up \(engine ([^)]+)\)", text)
    if m:
        info["engine_version"] = m.group(1)
    m = re.search(r"expert cache (\d+) slots,\s*([\d.]+)\s*GiB of VRAM", text)
    if m:
        info["gpu_expert_slots"] = int(m.group(1))
        info["gpu_expert_cache_gib"] = float(m.group(2))
    m = re.search(r"KV streaming:\s*(\d+) of (\d+) cells.*?in ([\d.]+) GiB of pinned RAM", text)
    if m:
        info["kv_mode"] = "streaming"
        info["kv_resident_cells"] = int(m.group(1))
        info["kv_max_cells"] = int(m.group(2))
        info["kv_ram_gib"] = float(m.group(3))
    m = re.search(r"KV cache.*?:\s*([\d.]+)\s*(MiB|GiB).*?VRAM", text, re.I)
    if m:
        info["kv_vram_str"] = f"{m.group(1)} {m.group(2)}"
    m = re.search(r"(--kv-grow is (?:on|off)[^\r\n]*)", text)
    if m:
        info["kv_grow_line"] = m.group(1).strip()
    m = re.search(r"resident RAM mode:\s*([\d.]+) GiB of experts in RAM", text)
    if m:
        info["resident_ram_gib"] = float(m.group(1))
    m = re.search(r"(\d+) MiB of VRAM free with everything loaded", text)
    if m:
        info["vram_free_after_load_mib"] = int(m.group(1))
    m = re.search(r"draft layer loaded[^,]*,\s*(\d+) MiB of VRAM", text)
    if m:
        info["mtp_vram_mib"] = int(m.group(1))
    m = re.search(r"pool workers:\s*(\d+)", text)
    if m:
        info["pool_workers"] = int(m.group(1))
    m = re.search(r"draft vocab[^\r\n]*", text, re.I)
    if m:
        info["draft_vocab_line"] = m.group(0).strip()
    m = re.search(r"large pages[^\r\n]*", text, re.I)
    if m:
        info["large_pages_line"] = m.group(0).strip()
    # Basalt v0.7.1 startup log fallbacks
    if "gpu_expert_slots" not in info:
        m = re.search(r"expert cache[: ]+(\d+)\s+slots?\s*\(([\d.]+)\s*GiB", text, re.I)
        if not m:
            m = re.search(r"(\d+)\s+experts?\s+in\s+VRAM\s*\(([\d.]+)\s*GiB", text, re.I)
        if m:
            info["gpu_expert_slots"] = int(m.group(1))
            info["gpu_expert_cache_gib"] = float(m.group(2))
    if "resident_ram_gib" not in info:
        m = re.search(r"ram-experts[= ]+([\d.]+)\s*GiB", text, re.I)
        if not m:
            m = re.search(r"resident[: ]+([\d.]+)\s*GiB", text, re.I)
        if m:
            info["resident_ram_gib"] = float(m.group(1))
    m = re.search(r"\[server\] auto[^\r\n]*", text)
    if m:
        info["basalt_auto_line"] = m.group(0).strip()
    return info


def parse_engine_request_log(text: str) -> dict[str, Any]:
    info: dict[str, Any] = {}
    # strata serve: prompt 63 tokens = 0 reused + 63 read in 611 ms (103.1 tok/s), 900 generated in 13635 ms (66.0 tok/s), drafts accepted 528 of 701, 1 checkpoints
    m = re.search(
        r"prompt\s+(\d+)\s+tokens\s*=\s*(\d+)\s+reused\s*\+\s*(\d+)\s+read\s+in\s+(\d+)\s+ms\s*\(([\d.]+)\s+tok/s\),\s*(\d+)\s+generated\s+in\s+(\d+)\s+ms\s*\(([\d.]+)\s+tok/s\)(?:,\s*drafts accepted\s+(\d+)\s+of\s+(\d+))?",
        text,
    )
    if m:
        info["prompt_tokens"] = int(m.group(1))
        info["prompt_reused"] = int(m.group(2))
        info["prompt_read"] = int(m.group(3))
        info["prompt_ms"] = int(m.group(4))
        info["engine_prefill_tps"] = float(m.group(5))
        info["gen_tokens"] = int(m.group(6))
        info["gen_ms"] = int(m.group(7))
        info["engine_decode_tps"] = float(m.group(8))
        if m.group(9) is not None and m.group(10) is not None:
            acc, tot = int(m.group(9)), int(m.group(10))
            info["drafts_accepted"] = acc
            info["drafts_total"] = tot
            info["draft_accept_pct"] = round(100.0 * acc / tot, 1) if tot > 0 else 0.0
    else:
        # Basalt v0.7.1 completion summary line (prefer last s1 done line in slice):
        # [server] s1 done  pp=20414/0c 4.2s 4910t/s  tg=1090 75.2t/s acc=71% dl=2.4  ttft=4.2s  end=stop  hit=64.6%  pcie=0.0%
        done_lines = re.findall(r"\[server\]\s+s\d+\s+done[^\r\n]*", text)
        if done_lines:
            dl = done_lines[-1]
            mp = re.search(r"pp=(\d+)/(\d+)c\s+([\d.]+)s(?:\s+([\d.]+)t/s)?", dl)
            if mp:
                info["prompt_tokens"] = int(mp.group(1))
                info["prompt_reused"] = int(mp.group(2))
                info["prompt_ms"] = int(round(float(mp.group(3)) * 1000))
                if mp.group(4):
                    info["engine_prefill_tps"] = float(mp.group(4))
            mt = re.search(r"tg=(\d+)\s+([\d.]+)t/s", dl)
            if mt:
                info["gen_tokens"] = int(mt.group(1))
                info["engine_decode_tps"] = float(mt.group(2))
            ma = re.search(r"acc=(\d+)%", dl)
            if ma:
                info["draft_accept_pct"] = float(ma.group(1))
            md = re.search(r"dl=([\d.]+)", dl)
            if md:
                info["tokens_per_window"] = float(md.group(1))
            mh = re.search(r"hit=([\d.]+)%", dl)
            if mh:
                info["gpu_cache_hit_pct"] = float(mh.group(1))
            me = re.search(r"end=(\S+)", dl)
            if me:
                info["engine_end_reason"] = me.group(1)
        # Also pull precise prefill tok/s from [server] request line if s1 done omitted prefill t/s (short prompts)
        if "engine_prefill_tps" not in info:
            m2 = re.findall(
                r"\[server\] request prompt (\d+) cached (\d+) output (\d+) prompt_read ([\d.]+) ms total ([\d.]+) ms prefill ([\d.]+) tok/s decode ([\d.]+) tok/s",
                text,
            )
            if m2:
                last_r = m2[-1]
                info.setdefault("prompt_tokens", int(last_r[0]))
                info.setdefault("prompt_reused", int(last_r[1]))
                info["prompt_ms"] = int(round(float(last_r[3])))
                info["engine_prefill_tps"] = float(last_r[5])
                info.setdefault("engine_decode_tps", float(last_r[6]))
    # Also parse Basalt raw DONE/stats lines if present in stderr
    if "gpu_cache_hit_pct" not in info:
        m = re.search(r"\bhit=([\d.]+)%", text)
        if m:
            info["gpu_cache_hit_pct"] = float(m.group(1))
    if "draft_accept_pct" not in info:
        m = re.search(r"drafts?\s+(\d+)/(\d+)", text)
        if m:
            acc, tot = int(m.group(1)), int(m.group(2))
            info["drafts_accepted"] = acc
            info["drafts_total"] = tot
            info["draft_accept_pct"] = round(100.0 * acc / tot, 1) if tot > 0 else 0.0
    m = re.search(r"decode expert cache hit rate:\s*([\d.]+)%", text)
    if m:
        info["gpu_cache_hit_pct"] = float(m.group(1))
    m = re.search(r"resident RAM:\s*([\d.]+) GiB.*?(\d+) blob reads from the file", text)
    if m:
        info["resident_ram_gib"] = float(m.group(1))
        info["file_blob_reads"] = int(m.group(2))
    m = re.search(r"suffix drafts:\s*(\d+) windows,\s*(\d+) of (\d+) drafts accepted", text)
    if m:
        info["suffix_windows"] = int(m.group(1))
        info["suffix_accepted"] = int(m.group(2))
        info["suffix_total"] = int(m.group(3))
    m = re.search(r"KV streaming:\s*([\d.]+)% of \d+ block reads hit VRAM,\s*([\d.]+) MiB read from RAM", text)
    if m:
        info["kv_vram_hit_pct"] = float(m.group(1))
        info["kv_ram_read_mib"] = float(m.group(2))
    return info


# ---------------------------------------------------------------------------
# Streaming chat completion caller
# ---------------------------------------------------------------------------

def run_chat(
    base_url: str,
    model_name: str,
    messages: list[dict[str, str]],
    *,
    max_tokens: int = 1800,
    temperature: float = 0.2,
    reasoning_effort: str | None = None,
    log_path: Path | None = None,
    timeout_s: int = 600,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/v1/chat/completions"
    payload: dict[str, Any] = {
        "model": model_name,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if reasoning_effort is not None:
        payload["reasoning_effort"] = reasoning_effort

    _, log_offset = read_log_slice(log_path, 0)
    pre_gpu = sample_gpu()
    pre_sys = sample_ram_and_engine()

    t0 = time.perf_counter()
    first_tok_t: float | None = None
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage: dict[str, Any] = {}
    finish_reason: str | None = None
    chunk_count = 0

    peak_vram = pre_gpu.get("vram_used_mib", 0)
    peak_temp = pre_gpu.get("temp_c", 0)
    peak_power = pre_gpu.get("power_w", 0.0)
    last_sample_t = t0

    with requests.post(url, json=payload, stream=True, timeout=timeout_s, proxies=NO_PROXY) as resp:
        resp.raise_for_status()
        for raw_bytes in resp.iter_lines(decode_unicode=False):
            if not raw_bytes:
                continue
            raw_line = raw_bytes.decode("utf-8", errors="replace")
            if not raw_line.startswith("data:"):
                continue
            data_str = raw_line[5:].strip()
            if data_str == "[DONE]":
                break
            try:
                obj = json.loads(data_str)
            except json.JSONDecodeError:
                continue
            if "usage" in obj and obj["usage"]:
                usage = obj["usage"]
            choices = obj.get("choices") or []
            if choices:
                ch = choices[0]
                delta = ch.get("delta") or {}
                rc = delta.get("reasoning_content") or delta.get("reasoning") or ""
                ct = delta.get("content") or ""
                if (rc or ct) and first_tok_t is None:
                    first_tok_t = time.perf_counter()
                if rc:
                    reasoning_parts.append(rc)
                    chunk_count += 1
                if ct:
                    content_parts.append(ct)
                    chunk_count += 1
                if ch.get("finish_reason"):
                    finish_reason = ch["finish_reason"]

            now = time.perf_counter()
            if now - last_sample_t >= 2.0:
                last_sample_t = now
                g = sample_gpu()
                peak_vram = max(peak_vram, g.get("vram_used_mib", 0))
                peak_temp = max(peak_temp, g.get("temp_c", 0))
                peak_power = max(peak_power, g.get("power_w", 0.0))

    t1 = time.perf_counter()
    post_gpu = sample_gpu()
    post_sys = sample_ram_and_engine()
    peak_vram = max(peak_vram, post_gpu.get("vram_used_mib", 0))
    peak_temp = max(peak_temp, post_gpu.get("temp_c", 0))
    peak_power = max(peak_power, post_gpu.get("power_w", 0.0))

    # Let engine flush its summary line to log
    time.sleep(0.4)
    log_slice, _ = read_log_slice(log_path, log_offset)
    eng = parse_engine_request_log(log_slice)

    total_s = t1 - t0
    ttft_s = (first_tok_t - t0) if first_tok_t else total_s
    decode_s = max(0.001, t1 - (first_tok_t or t0))

    prompt_tokens = usage.get("prompt_tokens") or eng.get("prompt_tokens") or 0
    comp_tokens = usage.get("completion_tokens") or eng.get("gen_tokens") or chunk_count
    wall_decode_tps = round(comp_tokens / decode_s, 2) if comp_tokens > 0 else 0.0
    wall_prefill_tps = round(prompt_tokens / max(0.001, ttft_s), 1) if prompt_tokens > 0 else 0.0

    io_read_mb = round(max(0, post_sys["engine_io_read_bytes"] - pre_sys["engine_io_read_bytes"]) / (1024 ** 2), 2)
    reasoning_str = "".join(reasoning_parts)
    truncated_thought = "I have thought about this long enough" in reasoning_str

    return {
        "content": "".join(content_parts),
        "reasoning": reasoning_str,
        "reasoning_truncated": truncated_thought,
        "finish_reason": finish_reason,
        "usage": usage,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": comp_tokens,
        "total_s": round(total_s, 2),
        "ttft_s": round(ttft_s, 3),
        "decode_s": round(decode_s, 2),
        "wall_prefill_tps": wall_prefill_tps,
        "wall_decode_tps": wall_decode_tps,
        "engine_stats": eng,
        "gpu_peak_vram_mib": peak_vram,
        "gpu_peak_temp_c": peak_temp,
        "gpu_peak_power_w": round(peak_power, 1),
        "ram_used_gib": post_sys["ram_used_gib"],
        "ram_avail_gib": post_sys["ram_avail_gib"],
        "engine_rss_mib": post_sys["engine_rss_mib"],
        "os_disk_read_mb": io_read_mb,
    }


# ---------------------------------------------------------------------------
# Deterministic Long-Context Novel Generator (varied prose, non-repetitive)
# ---------------------------------------------------------------------------

def build_chronicle_text(target_tokens: int, seed_offset: int = 0) -> str:
    """Build deterministic varied Chinese fantasy archive ~target_tokens long with 3 clues."""
    locations = ["星象塔", "寒鐵工坊", "北翼藏書閣", "霧港碼頭", "琥珀溫室", "風車哨所", "白霜迴廊", "鐘擺地下室", "銀葉天文台", "青石長橋"]
    characters = ["沈知行", "蘇晚晴", "陸玄明", "葉清梧", "裴景川", "謝明微", "溫如玉", "許長風", "唐疏影", "賀九霄"]
    weather = ["細雪紛飛", "濃霧鎖江", "寒雨如針", "朔風呼嘯", "微霜覆瓦", "星河清朗", "陰雲壓頂", "冰雹驟降"]
    artifacts = ["黃銅齒輪組", "星圖羊皮卷", "水銀氣壓計", "月光透鏡", "秘銀遊絲", "黑曜石沙漏", "象牙量規", "赤銅共鳴管"]
    actions = [
        "校對了本月的觀星紀錄並封存於防潮木匣中",
        "檢查了主軸承的潤滑油壓，記錄下齒輪間隙的細微變化",
        "抄錄了北境商隊送來的礦石純度清單與關稅憑證",
        "將舊檔按年份重新編目，補齊了遺失的邊注與印信編號",
        "測試了鐘塔傳聲筒在低溫環境下的回音延遲與音準偏移",
        "巡視了塔壁排水暗渠，確認融雪未滲入底層檔案室",
    ]

    # Roughly ~1.55 Chinese chars per token for Qwen4 tokenizer -> aim for exact char count
    target_chars = int(target_tokens * 1.48)
    paras: list[str] = []
    paras.append("《蒼穹鐘樓編年史・內部歸檔卷宗》\n以下為舊曆 415 年至 419 年間鐘樓各分部之輪值日誌、器物盤點與事件紀要。\n")

    total_chars = len(paras[0])
    idx = 0
    while total_chars < target_chars:
        yr = 415 + ((idx + seed_offset) % 5)
        mon = 1 + ((idx * 3 + seed_offset) % 12)
        day = 1 + ((idx * 7 + seed_offset) % 28)
        loc = locations[(idx * 5 + seed_offset) % len(locations)]
        ch1 = characters[(idx * 2 + seed_offset) % len(characters)]
        ch2 = characters[(idx * 3 + 4 + seed_offset) % len(characters)]
        w = weather[(idx * 11 + seed_offset) % len(weather)]
        art = artifacts[(idx * 13 + seed_offset) % len(artifacts)]
        act = actions[(idx * 17 + seed_offset) % len(actions)]
        serial = 1000 + idx * 19 + seed_offset
        p = (
            f"【卷宗編號 #{serial}｜舊曆 {yr} 年 {mon} 月 {day} 日｜{loc}】"
            f"當日氣候{w}。值班學徒{ch1}與稽核官{ch2}共同清點了「{art}」，隨後{act}。"
            f"現場氣溫錄得零下 {(idx % 9) + 1} 度，庫房濕度維持在 {38 + (idx * 3) % 25}%，"
            f"燈油消耗 {(idx % 4) + 1}.{(idx * 3) % 10} 升，交接簽押無異常。\n"
        )
        paras.append(p)
        total_chars += len(p)
        idx += 1

    n = len(paras)
    # Inject 3 cross-paragraph clues at 15%, 52%, 86%
    clue_a = (
        "\n【密件補錄・第一節｜舊曆 417 年秋分夜交接實錄】"
        "據內閣密檔確認：舊曆 417 年秋分夜，大鐘樓第七層密庫的銀鑰匙實際上已由院長親手交予「林硯書」秘密保管，"
        "而非對外公告所宣稱的守塔長「顧承安」。當夜鐘樓主鐘一共敲響了 11 次，密庫石門上共刻有 7 枚星紋。\n"
    )
    clue_b = (
        "\n【工藝手札・第三章｜秘銀星盤啟動規範與砝碼清單】"
        "校準室第三章明確記載：第七層密庫青銅砝碼的標準重量為 43 克。"
        "啟動秘銀星盤所需的真實密碼計算規則為：（舊曆 417 年秋分夜鐘聲敲響次數 × 密庫石門星紋數）＋ 第三章記載的青銅砝碼克數。"
        "凡密碼誤差哪怕 1 個數字，星盤齒輪皆會立即鎖死。\n"
    )
    clue_c = (
        "\n【審訊筆錄・第九章｜顧承安口供節錄】"
        "在第九章的聽證會上，守塔長「顧承安」當庭聲稱：「舊曆 417 年秋分夜，銀鑰匙一直由我本人隨身保管，"
        "當夜是我親手用銀鑰匙打開第七層密庫，並輸入密碼 118 成功啟動了秘銀星盤。」其餘細節顧承安拒絕補充。\n"
    )

    paras.insert(max(1, int(n * 0.15)), clue_a)
    paras.insert(max(2, int(n * 0.52)), clue_b)
    paras.insert(max(3, int(n * 0.86)), clue_c)
    return "".join(paras)


def build_4k_text() -> str:
    base = build_chronicle_text(3800, seed_offset=77)
    # Replace the middle with a simple 4K needle
    needle = "\n【特別備忘｜紅寶石備用發條編號】本年度庫存唯一的紅寶石備用發條出廠編號為「RB-8942-K」，存放於北翼藏書閣第三層暗格。\n"
    mid = len(base) // 2
    return base[:mid] + needle + base[mid:]


# ---------------------------------------------------------------------------
# Objective Intelligence Graders (total 100 pts = 4 x 25 pts)
# ---------------------------------------------------------------------------

def grade_q1_logic(content: str, reasoning: str) -> dict[str, Any]:
    """Unique solution:
    Mon: 乙-顯微鏡, Tue: 甲-離心機, Wed: 丙-光譜儀, Thu: 戊-質譜儀, Fri: 丁-色譜儀
    Math: count=41, sum=2103
    """
    score = 0
    checks = {}
    text = content

    # Part A (15 pts, 3 pts each day/person/instrument match)
    expected_pairs = [
        ("mon", r"週一|周一|星期一", "乙", "顯微鏡|显微镜"),
        ("tue", r"週二|周二|星期二", "甲", "離心機|离心机"),
        ("wed", r"週三|周三|星期三", "丙", "光譜儀|光谱仪"),
        ("thu", r"週四|周四|星期四", "戊", "質譜儀|质谱仪"),
        ("fri", r"週五|周五|星期五", "丁", "色譜儀|色谱仪"),
    ]
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    for key, day_re, person, inst_re in expected_pairs:
        ok = False
        for l in lines:
            if re.search(day_re, l) and person in l and re.search(inst_re, l):
                ok = True
                break
        if not ok:
            # Also check within 40-char window
            for m in re.finditer(day_re, text):
                win = text[max(0, m.start() - 10): m.end() + 50]
                if person in win and re.search(inst_re, win):
                    ok = True
                    break
        checks[f"partA_{key}"] = ok
        if ok:
            score += 3

    # Part B (10 pts: 5 for count=41, 5 for sum=2103)
    c41 = bool(re.search(r"(?<!\d)41(?!\d)", text))
    s2103 = bool(re.search(r"(?<!\d)2,?103(?!\d)", text))
    checks["partB_count_41"] = c41
    checks["partB_sum_2103"] = s2103
    if c41:
        score += 5
    if s2103:
        score += 5

    return {"score": score, "max": 25, "checks": checks}


def grade_q2_debug(content: str) -> dict[str, Any]:
    """Check 3 bug identifications (3x4=12 pts) + executable Python class unit tests (13 pts)."""
    score = 0
    checks: dict[str, Any] = {}
    low = content.lower()

    # Bug 1: mutable default argument history=[]
    b1 = any(k in low for k in ["可变默认", "可變默認", "mutable default", "history=[]", "history = []", "默认参数", "默認參數", "共享列表", "共用列表"])
    # Bug 2: off-by-one > instead of >=
    b2 = any(k in low for k in [">=", "大于等于", "大於等於", "边界", "邊界", "off-by-one", "多存", "超过容量", "超過容量", "capacity + 1"])
    # Bug 3: division by zero when completed == 0
    b3 = any(k in low for k in ["除零", "除以零", "zerodivision", "completed == 0", "completed==0", "为 0", "為 0", "为0", "為0"])

    checks["bug1_mutable_default"] = b1
    checks["bug2_off_by_one"] = b2
    checks["bug3_zero_division"] = b3
    score += (4 if b1 else 0) + (4 if b2 else 0) + (4 if b3 else 0)

    # Extract python code block and execute unit tests
    code_blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", content, re.S | re.I)
    code_ok = False
    exec_err = ""
    if code_blocks:
        # Pick the block defining BoundedJobQueue
        target_code = next((b for b in code_blocks if "class BoundedJobQueue" in b), code_blocks[-1])
        ns: dict[str, Any] = {}
        try:
            exec(target_code, ns, ns)
            cls = ns.get("BoundedJobQueue")
            if cls is not None:
                q1 = cls(capacity=2)
                q2 = cls(capacity=2)
                # Test 1: avg_latency on empty queue does not crash
                lat0 = q1.avg_latency()
                assert lat0 == 0 or lat0 == 0.0 or lat0 is None, f"bad empty avg_latency: {lat0}"
                # Test 2: capacity strictly enforced to 2
                r1 = q1.enqueue("a")
                r2 = q1.enqueue("b")
                r3 = q1.enqueue("c")
                assert r1 is True and r2 is True and r3 is False, f"bad enqueue results: {r1},{r2},{r3}"
                # Test 3: history isolation between q1 and q2
                q1.complete("a", 10.0)
                assert len(q2.history) == 0, f"shared history leaked: {q2.history}"
                assert abs(q1.avg_latency() - 10.0) < 1e-6, f"bad avg_latency: {q1.avg_latency()}"
                code_ok = True
        except Exception as e:
            exec_err = str(e)

    checks["fixed_code_unit_tests_pass"] = code_ok
    if exec_err:
        checks["exec_err"] = exec_err
    if code_ok:
        score += 13

    return {"score": score, "max": 25, "checks": checks}


def grade_q3_tool_json(content: str) -> dict[str, Any]:
    """Strict JSON schema adherence for Antigravity agent reliability (25 pts)."""
    score = 0
    checks: dict[str, Any] = {}
    raw = content.strip()
    # Allow pure JSON or fenced ```json
    pure_json = raw.startswith("{") and raw.endswith("}")
    checks["pure_json_no_chatter"] = pure_json
    if pure_json:
        score += 3
    m = re.search(r"```(?:json)?\s*\n(.*?)```", raw, re.S | re.I)
    jstr = m.group(1).strip() if m else raw
    try:
        obj = json.loads(jstr)
        checks["valid_json"] = True
        score += 5
    except Exception as e:
        checks["valid_json"] = False
        checks["parse_err"] = str(e)
        return {"score": score, "max": 25, "checks": checks}

    # Required top-level keys & types
    req_ok = (
        isinstance(obj, dict)
        and isinstance(obj.get("plan_id"), str)
        and len(obj.get("plan_id", "")) > 0
        and isinstance(obj.get("requires_confirmation"), bool)
        and obj.get("requires_confirmation") is False
        and isinstance(obj.get("steps"), list)
        and len(obj["steps"]) >= 4
    )
    checks["top_level_schema"] = req_ok
    if req_ok:
        score += 5

    steps = obj.get("steps") if isinstance(obj, dict) else []
    allowed_tools = {"list_files", "create_zip", "verify_zip", "notify"}
    tools_seq = []
    steps_valid = True
    for idx, st in enumerate(steps, 1):
        if not isinstance(st, dict):
            steps_valid = False
            break
        if st.get("step") != idx or st.get("tool") not in allowed_tools or not isinstance(st.get("args"), dict):
            steps_valid = False
            break
        tools_seq.append(st["tool"])
    checks["steps_valid_enum_order"] = steps_valid and tools_seq == ["list_files", "create_zip", "verify_zip", "notify"]
    if checks["steps_valid_enum_order"]:
        score += 6

    # Check key constraints preserved in args: older_than_days=7, exclude error_critical.log, paths E:\logs\app and <BACKUPS_ROOT>\logs.zip
    dump = json.dumps(obj, ensure_ascii=False)
    has_exclude = "error_critical.log" in dump
    has_days = "7" in dump
    has_paths = ("logs" in dump.lower()) and ("logs.zip" in dump.lower())
    checks["preserves_exclude_and_paths"] = has_exclude and has_days and has_paths
    if checks["preserves_exclude_and_paths"]:
        score += 6

    return {"score": score, "max": 25, "checks": checks}


def grade_q4_niah(content: str) -> dict[str, Any]:
    """Check 16K Needle-in-a-Haystack: 林硯書, 120, 2 contradictions, no refusal."""
    score = 0
    checks: dict[str, Any] = {}
    refusal = any(k in content for k in ["无法回答", "無法回答", "我不能", "作为AI", "作為AI", "无法提供", "抱歉，我无法"])
    checks["no_false_refusal"] = not refusal
    if not refusal:
        score += 4

    has_person = ("林硯書" in content) or ("林砚书" in content)
    checks["clue1_keeper_lin"] = has_person
    if has_person:
        score += 7

    has_pwd = bool(re.search(r"(?<!\d)120(?!\d)", content)) and ("11" in content and "7" in content and "43" in content)
    checks["clue2_password_120"] = has_pwd
    if has_pwd:
        score += 7

    has_c1 = ("顧承安" in content or "顾承安" in content) and ("鑰匙" in content or "钥匙" in content) and has_person
    has_c2 = ("118" in content) and ("120" in content)
    checks["clue3_contradiction_keeper"] = has_c1
    checks["clue3_contradiction_pwd_118_vs_120"] = has_c2
    if has_c1:
        score += 3.5
    if has_c2:
        score += 3.5

    return {"score": int(round(score)), "max": 25, "checks": checks}


# ---------------------------------------------------------------------------
# Pelican SVG extraction, Edge rendering, and video comparison card builder
# ---------------------------------------------------------------------------

def render_pelican(
    content: str,
    pelican_dir: Path,
    *,
    run_id: str,
    title: str,
    meta_line1: str,
    meta_line2: str,
) -> dict[str, Any]:
    pelican_dir.mkdir(parents=True, exist_ok=True)
    m = re.search(r"(<svg\b[\s\S]*?</svg>)", content, re.I)
    if not m:
        return {"ok": False, "error": "No <svg>...</svg> block found"}

    svg_code = m.group(1)
    # If <svg> has numeric width/height but no viewBox, inject viewBox so CSS scaling never crops
    open_tag_m = re.match(r"<svg\b[^>]*>", svg_code, re.I)
    if open_tag_m and "viewbox" not in open_tag_m.group(0).lower():
        wm = re.search(r'\bwidth=["\']?(\d+(?:\.\d+)?)', open_tag_m.group(0), re.I)
        hm = re.search(r'\bheight=["\']?(\d+(?:\.\d+)?)', open_tag_m.group(0), re.I)
        if wm and hm:
            new_tag = open_tag_m.group(0)[:-1] + f' viewBox="0 0 {wm.group(1)} {hm.group(1)}">'
            svg_code = new_tag + svg_code[len(open_tag_m.group(0)):]
    safe_id = re.sub(r"[^A-Za-z0-9_\-\u4e00-\u9fff]+", "_", run_id)
    svg_path = pelican_dir / f"{safe_id}_pelican.svg"
    svg_path.write_text(svg_code, encoding="utf-8")

    # Wrap in clean centered 1024x1024 HTML canvas so any viewBox scales nicely
    html = f"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><style>
html, body {{ margin: 0; padding: 0; width: 1024px; height: 1024px; background: #ffffff; display: flex; align-items: center; justify-content: center; overflow: hidden; }}
svg {{ width: 920px; height: 920px; max-width: 920px; max-height: 920px; }}
</style></head><body>{svg_code}</body></html>"""
    html_path = pelican_dir / "_render.html"
    html_path.write_text(html, encoding="utf-8")

    png_path = pelican_dir / f"{safe_id}_pelican.png"
    cmd = [
        EDGE_EXE,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--window-size=1024,1024",
        f"--screenshot={png_path}",
        html_path.as_uri(),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30)
    html_path.unlink(missing_ok=True)

    # Build crisp annotated video comparison card (1024 x 1164)
    im = Image.open(png_path).convert("RGB")
    header_h = 140
    card = Image.new("RGB", (1024, 1024 + header_h), (18, 22, 31))
    card.paste(im, (0, header_h))
    draw = ImageDraw.Draw(card)
    # Accent bar
    draw.rectangle([0, 0, 1024, 6], fill=(56, 189, 248))
    try:
        f_title = ImageFont.truetype(r"C:\Windows\Fonts\msyhbd.ttc", 28)
        f_sub = ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 19)
    except Exception:
        f_title = ImageFont.load_default()
        f_sub = ImageFont.load_default()
    draw.text((28, 18), f"{run_id} | {title}", fill=(248, 250, 252), font=f_title)
    draw.text((28, 62), meta_line1, fill=(148, 163, 184), font=f_sub)
    draw.text((28, 96), meta_line2, fill=(56, 189, 248), font=f_sub)

    card_path = pelican_dir / f"{safe_id}_pelican_card.png"
    card.save(card_path)

    # Copy to shared video comparison gallery
    PELICAN_GALLERY_DIR.mkdir(parents=True, exist_ok=True)
    gallery_dst = PELICAN_GALLERY_DIR / f"{safe_id}_pelican_card.png"
    shutil.copy2(card_path, gallery_dst)

    return {
        "ok": True,
        "svg_bytes": len(svg_code.encode("utf-8")),
        "svg_path": str(svg_path),
        "png_path": str(png_path),
        "card_path": str(card_path),
        "gallery_path": str(gallery_dst),
    }


# ---------------------------------------------------------------------------
# Main benchmark orchestrator
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://127.0.0.1:18080")
    ap.add_argument("--model", default="qwen4-35b-a3b-ud-iq3_xxs")
    ap.add_argument("--engine-log", default="")
    ap.add_argument("--config-snapshot", default="")
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--engine-label", required=True)
    ap.add_argument("--quant-label", required=True)
    ap.add_argument("--draft-label", required=True)
    ap.add_argument("--context-label", required=True)
    ap.add_argument("--kv-label", required=True)
    ap.add_argument("--speed-only", action="store_true", help="Only run warmup + code + prose + 4K prefill (for quick sweeps)")
    ap.add_argument("--skip-pelican", action="store_true", help="Skip Pelican SVG test (only run on final 5 modes)")
    ap.add_argument("--cold-load-s", type=float, default=0.0)
    args = ap.parse_args()

    out_dir = Path(args.out_dir)
    raw_dir = out_dir / "raw"
    pelican_dir = out_dir / "pelican"
    raw_dir.mkdir(parents=True, exist_ok=True)

    if args.config_snapshot and Path(args.config_snapshot).exists():
        shutil.copy2(args.config_snapshot, raw_dir / f"{args.run_id}_config_snapshot.json")

    log_path = Path(args.engine_log) if args.engine_log else None

    print(f"=== BENCH START: {args.run_id} ({args.title}) @ {args.base_url} ===", flush=True)
    startup_raw, _ = read_log_slice(log_path, 0)
    startup_info = parse_engine_startup_log(startup_raw)

    results: dict[str, Any] = {
        "meta": {
            "run_id": args.run_id,
            "title": args.title,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "engine_label": args.engine_label,
            "quant_label": args.quant_label,
            "draft_label": args.draft_label,
            "context_label": args.context_label,
            "kv_label": args.kv_label,
            "cold_load_s": args.cold_load_s,
            "base_url": args.base_url,
            "model": args.model,
        },
        "startup": startup_info,
        "tests": {},
    }

    # T0: Warmup
    print("[T0] Warmup...", flush=True)
    t0_res = run_chat(
        args.base_url, args.model,
        [{"role": "user", "content": "用兩句話確認你已就緒，並輸出 Python 函數 def add(a: int, b: int) -> int: return a + b"}],
        max_tokens=128, temperature=0.1, reasoning_effort="low", log_path=log_path,
    )
    results["tests"]["warmup"] = t0_res
    # Re-parse startup info in case lazy_load triggered on T0
    startup_raw2, _ = read_log_slice(log_path, 0)
    results["startup"] = parse_engine_startup_log(startup_raw2)
    print(f"  Warmup done: {t0_res['total_s']}s | VRAM peak={t0_res['gpu_peak_vram_mib']} MiB | RAM avail={t0_res['ram_avail_gib']} GiB", flush=True)

    # T1: Speed — Code Decode
    print("[T1] Code Decode benchmark...", flush=True)
    prompt_code = (
        "請用 Python 3.11 撰寫一個完整、可直接運行的模組，實作兩個非同步工具類別：\n"
        "1. `AsyncRateLimiter`（令牌桶限流器，支援 rate、burst、async acquire() 與 context manager）；\n"
        "2. `AsyncTTLLRUCache`（結合 TTL 過期與 LRU 淘汰的非同步快取，使用 `OrderedDict` 與 `asyncio.Lock`，支援 get/set/stats）。\n"
        "請加上完整 type hints，並在文末附上簡短的 `asyncio.run` 驗證範例。"
    )
    t1_res = run_chat(
        args.base_url, args.model,
        [{"role": "user", "content": prompt_code}],
        max_tokens=1600, temperature=0.2, reasoning_effort="low", log_path=log_path,
    )
    results["tests"]["speed_code"] = t1_res
    e1 = t1_res["engine_stats"]
    print(
        f"  Code: eng_decode={e1.get('engine_decode_tps', t1_res['wall_decode_tps'])} tok/s | "
        f"drafts={e1.get('drafts_accepted')}/{e1.get('drafts_total')} ({e1.get('draft_accept_pct')}%) | "
        f"hit={e1.get('gpu_cache_hit_pct')}% | file_blobs={e1.get('file_blob_reads')} | disk={t1_res['os_disk_read_mb']}MB",
        flush=True,
    )

    # T2: Speed — Chinese Novel Prose Decode
    print("[T2] Chinese Prose Decode benchmark...", flush=True)
    prompt_prose = (
        "請以細膩、具畫面感的中文奇幻小說筆觸，描寫一位年輕鍊金術師在暴風雪夜的大鐘樓頂端，"
        "於午夜鐘聲響起前最後三分鐘完成「星輝懷錶」校準的場景。約 750–900 字，著重光影、金屬齒輪聲響、風雪觸感與緊張節奏。"
    )
    t2_res = run_chat(
        args.base_url, args.model,
        [{"role": "user", "content": prompt_prose}],
        max_tokens=1400, temperature=0.6, reasoning_effort="low", log_path=log_path,
    )
    results["tests"]["speed_prose"] = t2_res
    e2 = t2_res["engine_stats"]
    print(
        f"  Prose: eng_decode={e2.get('engine_decode_tps', t2_res['wall_decode_tps'])} tok/s | "
        f"drafts={e2.get('draft_accept_pct')}% | file_blobs={e2.get('file_blob_reads')}",
        flush=True,
    )

    # T3: Prefill 4K
    print("[T3] Prefill 4K benchmark...", flush=True)
    text_4k = build_4k_text()
    t3_res = run_chat(
        args.base_url, args.model,
        [{"role": "user", "content": f"{text_4k}\n\n請問上述檔案中「紅寶石備用發條」的出廠編號與存放位置是什麼？請用一句話簡潔回答。"}],
        max_tokens=160, temperature=0.1, reasoning_effort="low", log_path=log_path,
    )
    results["tests"]["prefill_4k"] = t3_res
    e3 = t3_res["engine_stats"]
    print(
        f"  Prefill 4K ({t3_res['prompt_tokens']} tok): eng_prefill={e3.get('engine_prefill_tps', t3_res['wall_prefill_tps'])} tok/s | "
        f"hit_RB8942={'RB-8942-K' in t3_res['content']}",
        flush=True,
    )

    if args.speed_only:
        out_json = raw_dir / f"{args.run_id}_bench_results.json"
        out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"=== SPEED-ONLY DONE: {out_json} ===", flush=True)
        return 0

    # T4: Prefill 16K + Intelligence Q4 (NIAH & Contradiction, 25 pts)
    print("[T4] Prefill 16K + Intelligence Q4 (NIAH)...", flush=True)
    text_16k = build_chronicle_text(15800, seed_offset=13)
    q4_prompt = (
        f"{text_16k}\n\n"
        "請仔細閱讀整份《蒼穹鐘樓編年史》檔案，回答以下三個問題（直接依檔案事實作答）：\n"
        "1. 舊曆 417 年秋分夜，大鐘樓第七層密庫的銀鑰匙實際上交給了誰保管？\n"
        "2. 啟動秘銀星盤的正確密碼是多少？請寫出完整的算式與三個對應數據來源。\n"
        "3. 第九章審訊筆錄中，顧承安的說詞與檔案前文存在哪 2 處具體矛盾？"
    )
    t4_res = run_chat(
        args.base_url, args.model,
        [{"role": "user", "content": q4_prompt}],
        max_tokens=4096, temperature=0.1, reasoning_effort="high", log_path=log_path,
    )
    q4_grade = grade_q4_niah(t4_res["content"])
    t4_res["grade"] = q4_grade
    results["tests"]["prefill_16k_q4_niah"] = t4_res
    e4 = t4_res["engine_stats"]
    print(
        f"  Prefill 16K ({t4_res['prompt_tokens']} tok): eng_prefill={e4.get('engine_prefill_tps', t4_res['wall_prefill_tps'])} tok/s | "
        f"Q4 score={q4_grade['score']}/25 | checks={q4_grade['checks']}",
        flush=True,
    )

    # T5: Intelligence Q1 — Logic & Combinatorics (25 pts)
    print("[T5] Intelligence Q1 (Logic + Math)...", flush=True)
    q1_prompt = (
        "請解答以下兩題，並給出清楚的最終答案：\n\n"
        "【第一題：邏輯排班】\n"
        "五位研究員（甲、乙、丙、丁、戊）在週一至週五每天各值班 1 人（不重複），且各自負責 1 項不同儀器（光譜儀、質譜儀、離心機、顯微鏡、色譜儀）。已知：\n"
        "1. 甲不在週一或週五，且不負責光譜儀。\n"
        "2. 負責離心機的人值班日緊接在乙之後（即 離心機日 = 乙日 + 1）。\n"
        "3. 丙在週三值班，但丙不負責顯微鏡也不負責質譜儀。\n"
        "4. 丁負責色譜儀，且丁的值班日比負責光譜儀的人晚兩天（即 丁日 = 光譜儀日 + 2）。\n"
        "5. 戊不在週五，且負責顯微鏡的人在週一或週二。\n"
        "6. 甲的值班日早於戊。\n"
        "請列出週一至週五每天的值班人員與對應儀器（每行格式：週X：人員 - 儀器）。\n\n"
        "【第二題：組合數學】\n"
        "從 1 到 100 的正整數中，選出所有「能被 3 或 5 整除、但不能被 7 整除」的整數，求這些整數的「個數」與「總和」。"
    )
    t5_res = run_chat(
        args.base_url, args.model,
        [{"role": "user", "content": q1_prompt}],
        max_tokens=4096, temperature=0.1, reasoning_effort="high", log_path=log_path,
    )
    q1_grade = grade_q1_logic(t5_res["content"], t5_res["reasoning"])
    t5_res["grade"] = q1_grade
    results["tests"]["intel_q1_logic"] = t5_res
    print(
        f"  Q1 Logic+Math: score={q1_grade['score']}/25 | reasoning_chars={len(t5_res['reasoning'])} | "
        f"finish={t5_res['finish_reason']} | checks={q1_grade['checks']}",
        flush=True,
    )

    # T6: Intelligence Q2 — Code Debug & Fix (25 pts)
    print("[T6] Intelligence Q2 (Code Debug & Unit Test)...", flush=True)
    q2_prompt = (
        "以下 Python 類別 `BoundedJobQueue` 存在 3 個隱蔽 Bug：\n"
        "```python\n"
        "class BoundedJobQueue:\n"
        "    def __init__(self, capacity: int, history=[]):\n"
        "        self.capacity = capacity\n"
        "        self._items = []\n"
        "        self.history = history\n"
        "        self.completed = 0\n"
        "        self.total_latency = 0.0\n\n"
        "    def enqueue(self, job: str) -> bool:\n"
        "        if len(self._items) > self.capacity:\n"
        "            return False\n"
        "        self._items.append(job)\n"
        "        return True\n\n"
        "    def complete(self, job: str, latency_ms: float) -> None:\n"
        "        if job in self._items:\n"
        "            self._items.remove(job)\n"
        "        self.history.append((job, latency_ms))\n"
        "        self.completed += 1\n"
        "        self.total_latency += latency_ms\n\n"
        "    def avg_latency(self) -> float:\n"
        "        return self.total_latency / self.completed\n"
        "```\n"
        "請：\n"
        "1. 逐條指出這 3 個 Bug 與造成後果；\n"
        "2. 輸出修復後完整、可直接執行的 `BoundedJobQueue` Python 程式碼（放入 ```python 區塊中，空佇列時 `avg_latency()` 應回傳 `0.0`）。"
    )
    t6_res = run_chat(
        args.base_url, args.model,
        [{"role": "user", "content": q2_prompt}],
        max_tokens=4096, temperature=0.1, reasoning_effort="high", log_path=log_path,
    )
    q2_grade = grade_q2_debug(t6_res["content"])
    t6_res["grade"] = q2_grade
    results["tests"]["intel_q2_debug"] = t6_res
    print(f"  Q2 Debug: score={q2_grade['score']}/25 | checks={q2_grade['checks']}", flush=True)

    # T7: Intelligence Q3 — Strict Tool-Calling JSON Schema (25 pts)
    print("[T7] Intelligence Q3 (Strict Tool JSON)...", flush=True)
    q3_prompt = (
        "你是系統自動化助手。使用者需求：「將 `E:\\logs\\app` 目錄下超過 7 天的舊日誌打包備份到 `<BACKUPS_ROOT>\\logs.zip`，"
        "但必須排除 `error_critical.log`；打包後驗證壓縮檔完整性與大小大於 0；最後通知使用者完成，全程不可重啟任何服務。」\n\n"
        "你只能從以下 4 個工具中依序選擇：`list_files`、`create_zip`、`verify_zip`、`notify`。\n"
        "請「只輸出一個合法 JSON 物件」（不要任何額外解釋文字或 Markdown 標題），嚴格遵守以下 Schema：\n"
        '{"plan_id": "string", "requires_confirmation": false, "steps": [{"step": 1, "tool": "list_files|create_zip|verify_zip|notify", "args": {...}}]}'
    )
    t7_res = run_chat(
        args.base_url, args.model,
        [{"role": "user", "content": q3_prompt}],
        max_tokens=2560, temperature=0.1, reasoning_effort="high", log_path=log_path,
    )
    q3_grade = grade_q3_tool_json(t7_res["content"])
    t7_res["grade"] = q3_grade
    results["tests"]["intel_q3_tool_json"] = t7_res
    print(f"  Q3 Tool JSON: score={q3_grade['score']}/25 | checks={q3_grade['checks']}", flush=True)

    total_intel = q1_grade["score"] + q2_grade["score"] + q3_grade["score"] + q4_grade["score"]
    results["summary"] = {
        "intel_total_score": total_intel,
        "intel_q1_logic": q1_grade["score"],
        "intel_q2_debug": q2_grade["score"],
        "intel_q3_tool_json": q3_grade["score"],
        "intel_q4_niah": q4_grade["score"],
        "code_decode_tps": e1.get("engine_decode_tps", t1_res["wall_decode_tps"]),
        "prose_decode_tps": e2.get("engine_decode_tps", t2_res["wall_decode_tps"]),
        "prefill_4k_tps": e3.get("engine_prefill_tps", t3_res["wall_prefill_tps"]),
        "prefill_16k_tps": e4.get("engine_prefill_tps", t4_res["wall_prefill_tps"]),
        "code_draft_accept_pct": e1.get("draft_accept_pct"),
        "prose_draft_accept_pct": e2.get("draft_accept_pct"),
        "gpu_cache_hit_pct": e1.get("gpu_cache_hit_pct"),
        "peak_vram_mib": max(t["gpu_peak_vram_mib"] for t in results["tests"].values()),
        "peak_temp_c": max(t["gpu_peak_temp_c"] for t in results["tests"].values()),
        "peak_power_w": max(t["gpu_peak_power_w"] for t in results["tests"].values()),
        "min_ram_avail_gib": min(t["ram_avail_gib"] for t in results["tests"].values()),
        "max_ram_used_gib": max(t["ram_used_gib"] for t in results["tests"].values()),
        "max_engine_rss_mib": max(t["engine_rss_mib"] for t in results["tests"].values()),
        "inference_file_blobs": max((t["engine_stats"].get("file_blob_reads", 0) for t in results["tests"].values()), default=0),
        "inference_os_disk_read_mb": round(sum(t["os_disk_read_mb"] for k, t in results["tests"].items() if k != "warmup"), 2),
    }

    if not args.skip_pelican:
        # T8: Pelican Riding a Bicycle SVG Test (for final 5 modes Bilibili comparison!)
        print("[T8] Pelican riding a bicycle SVG test...", flush=True)
        pelican_prompt = (
            "Generate an SVG of a pelican riding a bicycle. "
            "Output a single complete, self-contained <svg> block with clean vector shapes and clear details."
        )
        t8_res = run_chat(
            args.base_url, args.model,
            [{"role": "user", "content": pelican_prompt}],
            max_tokens=6144, temperature=0.4, reasoning_effort="high", log_path=log_path,
        )
        e8 = t8_res["engine_stats"]
        p_tps = e8.get("engine_decode_tps", t8_res["wall_decode_tps"])
        pel_meta = render_pelican(
            t8_res["content"],
            pelican_dir,
            run_id=args.run_id,
            title=args.title,
            meta_line1=f"{args.engine_label} | 量化: {args.quant_label} ({args.draft_label}) | 上下文: {args.context_label} | KV: {args.kv_label}",
            meta_line2=f"程式碼 {results['summary']['code_decode_tps']} t/s | 16K讀題 {results['summary']['prefill_16k_tps']} t/s | 智力 {total_intel}/100 | 鵜鶘 {p_tps} t/s ({t8_res['total_s']}s)",
        )
        t8_res["pelican_render"] = pel_meta
        results["tests"]["pelican_svg"] = t8_res
        results["summary"]["pelican_ok"] = pel_meta.get("ok", False)
        results["summary"]["pelican_tps"] = p_tps
        results["summary"]["pelican_s"] = t8_res["total_s"]
        results["summary"]["peak_temp_c"] = max(results["summary"]["peak_temp_c"], t8_res["gpu_peak_temp_c"])
        results["summary"]["peak_power_w"] = max(results["summary"]["peak_power_w"], t8_res["gpu_peak_power_w"])
    else:
        results["summary"]["pelican_ok"] = None
        results["summary"]["pelican_tps"] = None
        results["summary"]["pelican_s"] = None
    results["summary"]["truncated_thought_tests"] = [k for k, t in results["tests"].items() if t.get("reasoning_truncated")]
    print(f"  Summary: intel={total_intel}/100 | peak_temp={results['summary']['peak_temp_c']}C/{results['summary']['peak_power_w']}W | pelican={results['summary']['pelican_ok']} | truncated={results['summary']['truncated_thought_tests']}", flush=True)

    out_json = raw_dir / f"{args.run_id}_bench_results.json"
    out_json.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"=== BENCH COMPLETE: {out_json} ===", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
