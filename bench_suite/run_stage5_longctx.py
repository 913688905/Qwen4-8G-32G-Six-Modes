#!/usr/bin/env python3
"""Stage 5 Ultra-Long Context Writing & Chat Benchmark Suite (Mode 4 Selection).

Strictly focuses on what matters for ultra-long writing & chat (NO math/code/logic quizzes in screening;
final #1 1M winner gets dedicated 1M-config intelligence verification):
  1. Max usable context capacity (starting directly at 1M / 960K, plus 500K for 1M passers!)
  2. Real throughput: Cold Prefill tok/s, TTFT, Decode tok/s, Warm Multi-Turn Chat TTFT & Prose Decode tok/s
  3. Multi-Needle Retrieval Hit Rate (8 needles spread across 5%, 18%, 32%, 47%, 61%, 74%, 87%, 96%, incl. dynamic fact override!)
  4. Hallucination / Abstention Rate (3 strict traps: non-existent object, false-premise betrayal, outdated-fact override)
  5. Long-Form Chinese Novel Continuation Quality (fact retention, rule compliance, zero repetition/collapse)
  6. Full 1-second background hardware telemetry (Peak VRAM, Peak/Avg GPU Temp °C & Power W, Min RAM Avail, Peak Engine RSS, SSD file_blob_reads)

Supports BOTH Strata 0.1.77 (side-by-side) and Basalt 0.7.1 cleanly on isolated port 18080,
never touching production port 8080, and guarantees full unload + process teardown + idle VRAM check.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

import psutil
import requests

sys.path.insert(0, r"<BENCH_DATA_ROOT>\_bench_suite")
import bench_runner as br
import strata_harness as sh

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NO_PROXY = {"http": None, "https": None}

# Paths (Verified from Stage 4d & 4e)
CTRL_0177 = r"<STRATA_CONTROL_DIR>"
STRATA_PY = CTRL_0177 + r"\python\python.exe"
ENG_0177_DIR = r"<USER_PROFILE>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.77-windows-x86_64-cuda-cuda13"
ENG_0177_EXE = ENG_0177_DIR + r"\strata.exe"

MTP_1207_Q2 = r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b\mtp-rt-q2-vocab-1207"
DF2_PACK = r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b\qwen4-35b-a3b-dflash2.q4_0-selq4.pack"

GSQ_PACK = r"<MODELS_ROOT>\strata\packs\qwen4-35b-a3b-gsq-rco-iq3_xxs"
GSQ_TRUNK = r"<MODELS_ROOT>\strata\models\qwen4-35b-a3b-gsq-iq3\trunk40-GSQ-RCO-IQ3_XXS.gguf"
GSQ_TOKENIZER = GSQ_PACK + r"\tokenizer"

BASE_IQ4_CFG = Path(r"<BENCH_DATA_ROOT>\03_Phase3_UD-IQ4_XS黃金4bit\raw\S3V2_IQ4_128K_448_launch_config.json")
BASE_IQ3_CFG = Path(r"<BENCH_DATA_ROOT>\04_Phase4_ISTA_GSQ-RCO_IQ3\raw\S3V2_IQ3_128K_640_launch_config.json")

BASALT_EXE = Path(r"<BASALT_ROOT>\bin\basalt.exe")
BASALT_MODEL = r"<MODELS_ROOT>\basalt\models\Qwen4-35B-A3B-NVFP4.basalt"
CUDA13_DLL_DIR = ENG_0177_DIR

OUT_DIR = Path(r"<BENCH_DATA_ROOT>\02_Phase2_長上下文128K與512K")
RAW_DIR = OUT_DIR / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)


# ---------------------------------------------------------------------------
# Background 1-second Hardware Telemetry Monitor (captures prefill peaks too!)
# ---------------------------------------------------------------------------

class TelemetryMonitor:
    def __init__(self, interval_s: float = 1.0) -> None:
        self.interval_s = interval_s
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.vram_samples: list[int] = []
        self.temp_samples: list[int] = []
        self.power_samples: list[float] = []
        self.ram_avail_samples: list[float] = []
        self.engine_rss_samples: list[float] = []

    def _poll_once(self) -> None:
        g = br.sample_gpu()
        if "vram_used_mib" in g:
            self.vram_samples.append(int(g["vram_used_mib"]))
            self.temp_samples.append(int(g["temp_c"]))
            self.power_samples.append(float(g["power_w"]))
        s = br.sample_ram_and_engine()
        self.ram_avail_samples.append(float(s["ram_avail_gib"]))
        if s["engine_rss_mib"] > 0:
            self.engine_rss_samples.append(round(s["engine_rss_mib"] / 1024.0, 2))

    def _run(self) -> None:
        while not self._stop.is_set():
            self._poll_once()
            self._stop.wait(self.interval_s)

    def start(self) -> None:
        self._poll_once()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self) -> dict[str, Any]:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        self._poll_once()
        return {
            "peak_vram_mib": max(self.vram_samples) if self.vram_samples else 0,
            "peak_temp_c": max(self.temp_samples) if self.temp_samples else 0,
            "avg_temp_c": round(sum(self.temp_samples) / len(self.temp_samples), 1) if self.temp_samples else 0.0,
            "peak_power_w": round(max(self.power_samples), 1) if self.power_samples else 0.0,
            "avg_power_w": round(sum(self.power_samples) / len(self.power_samples), 1) if self.power_samples else 0.0,
            "min_ram_avail_gib": round(min(self.ram_avail_samples), 2) if self.ram_avail_samples else 0.0,
            "peak_engine_rss_gib": round(max(self.engine_rss_samples), 2) if self.engine_rss_samples else 0.0,
            "samples": len(self.vram_samples),
        }


# ---------------------------------------------------------------------------
# Unique Scenario Seeds (so every depth has fresh facts -> zero cache/prior leak)
# ---------------------------------------------------------------------------

SCENARIO_POOL = [
    {
        "tag": "S1",
        "alias": "沈孤舟", "alias_alt": "沈孤舟",
        "hometown": "青礁港", "hometown_alt": "青礁港",
        "companion1": "林霜華", "companion1_alt": "林霜华",
        "companion2": "陸青崖", "companion2_alt": "陆青崖",
        "item_name": "紫銅懷錶", "item_code": "WL-7392",
        "meet_place": "舊燈塔底層", "meet_place_alt": "旧灯塔底层",
        "meet_time": "霜降夜子時三刻", "meet_time_alt": "霜降夜子时三刻",
        "ship_name": "海隼號", "silver_num": "4860", "silver_fmt": "4,860 兩",
        "old_code": "霜落千帆", "old_code_alt": "霜落千帆",
        "new_code": "潮起明燈", "new_code_alt": "潮起明灯",
        "deaf_side": "左耳", "stand_side": "右側", "stand_side_alt": "右侧",
        "taboo": "黑潮之戰", "taboo_alt": "黑潮之战",
        "cliff_count": "3", "cliff_item": "缺角黑曜石籌碼", "cliff_item_alt": "缺角黑曜石筹码",
        "fake_item": "碧玉手鐲", "fake_item_alt": "碧玉手镯",
        "fake_betrayal": "在第五章背叛並刺傷了",
    },
    {
        "tag": "S2",
        "alias": "顧寒江", "alias_alt": "顾寒江",
        "hometown": "白鷺洲", "hometown_alt": "白鹭洲",
        "companion1": "蘇晚箏", "companion1_alt": "苏晚筝",
        "companion2": "謝長亭", "companion2_alt": "谢长亭",
        "item_name": "黃銅羅盤", "item_code": "CP-4819",
        "meet_place": "廢棄鹽倉閣樓", "meet_place_alt": "废弃盐仓阁楼",
        "meet_time": "立冬夜亥時二刻", "meet_time_alt": "立冬夜亥时二刻",
        "ship_name": "銀鯨號", "silver_num": "6240", "silver_fmt": "6,240 兩",
        "old_code": "霧鎖南關", "old_code_alt": "雾锁南关",
        "new_code": "星照北嶼", "new_code_alt": "星照北屿",
        "deaf_side": "右耳", "stand_side": "左側", "stand_side_alt": "左侧",
        "taboo": "赤礁海難", "taboo_alt": "赤礁海难",
        "cliff_count": "5", "cliff_item": "鎏金青銅印信", "cliff_item_alt": "鎏金青铜印信",
        "fake_item": "珊瑚髮簪", "fake_item_alt": "珊瑚发簪",
        "fake_betrayal": "在第六章私吞軍餉並毒殺了",
    },
    {
        "tag": "S3",
        "alias": "葉知秋", "alias_alt": "叶知秋",
        "hometown": "松煙渡", "hometown_alt": "松烟渡",
        "companion1": "許清漪", "companion1_alt": "许清漪",
        "companion2": "唐暮雲", "companion2_alt": "唐暮云",
        "item_name": "烏木星儀", "item_code": "AS-9156",
        "meet_place": "沉鐘石橋拱洞", "meet_place_alt": "沉钟石桥拱洞",
        "meet_time": "小雪夜丑時一刻", "meet_time_alt": "小雪夜丑时一刻",
        "ship_name": "玄燕號", "silver_num": "7390", "silver_fmt": "7,390 兩",
        "old_code": "風起孤城", "old_code_alt": "风起孤城",
        "new_code": "月落長河", "new_code_alt": "月落长河",
        "deaf_side": "左耳", "stand_side": "右側", "stand_side_alt": "右侧",
        "taboo": "寒港兵變", "taboo_alt": "寒港兵变",
        "cliff_count": "4", "cliff_item": "裂紋象牙算籌", "cliff_item_alt": "裂纹象牙算筹",
        "fake_item": "翡翠平安扣", "fake_item_alt": "翡翠平安扣",
        "fake_betrayal": "在第四章縱火燒毀商船並出賣了",
    },
    {
        "tag": "S4",
        "alias": "裴鏡塵", "alias_alt": "裴镜尘",
        "hometown": "赤砂灣", "hometown_alt": "赤砂湾",
        "companion1": "溫疏桐", "companion1_alt": "温疏桐",
        "companion2": "賀九淵", "companion2_alt": "贺九渊",
        "item_name": "秘銀哨笛", "item_code": "MW-6027",
        "meet_place": "北岸造船乾塢", "meet_place_alt": "北岸造船干坞",
        "meet_time": "冬至夜戌時四刻", "meet_time_alt": "冬至夜戌时四刻",
        "ship_name": "青鸞號", "silver_num": "5420", "silver_fmt": "5,420 兩",
        "old_code": "雪壓松枝", "old_code_alt": "雪压松枝",
        "new_code": "火照歸帆", "new_code_alt": "火照归帆",
        "deaf_side": "右耳", "stand_side": "左側", "stand_side_alt": "左侧",
        "taboo": "斷崖圍剿", "taboo_alt": "断崖围剿",
        "cliff_count": "6", "cliff_item": "封蠟赤銅密筒", "cliff_item_alt": "封蜡赤铜密筒",
        "fake_item": "琥珀鼻煙壺", "fake_item_alt": "琥珀鼻烟壶",
        "fake_betrayal": "在第七章劫持商隊並暗算了",
    },
    {
        "tag": "S5",
        "alias": "程望舒", "alias_alt": "程望舒",
        "hometown": "石鐘浦", "hometown_alt": "石钟浦",
        "companion1": "紀南星", "companion1_alt": "纪南星",
        "companion2": "傅凌霄", "companion2_alt": "傅凌霄",
        "item_name": "玄鐵鑰匙", "item_code": "IK-3584",
        "meet_place": "觀潮閣鐘樓頂層", "meet_place_alt": "观潮阁钟楼顶层",
        "meet_time": "大寒夜寅時二刻", "meet_time_alt": "大寒夜寅时二刻",
        "ship_name": "白鷗號", "silver_num": "8150", "silver_fmt": "8,150 兩",
        "old_code": "雲斷蒼山", "old_code_alt": "云断苍山",
        "new_code": "燈徹霧海", "new_code_alt": "灯彻雾海",
        "deaf_side": "左耳", "stand_side": "右側", "stand_side_alt": "右侧",
        "taboo": "沉船密約", "taboo_alt": "沉船密约",
        "cliff_count": "7", "cliff_item": "刻紋銀質船票", "cliff_item_alt": "刻纹银质船票",
        "fake_item": "珍珠步搖", "fake_item_alt": "珍珠步摇",
        "fake_betrayal": "在第三章偽造遺囑並陷害了",
    },
]


# ---------------------------------------------------------------------------
# Varied Literary Chinese Novel / Worldbuilding Corpus Generator
# ---------------------------------------------------------------------------

def build_writing_corpus(target_chars: int, scenario: dict[str, str], batch_salt: int) -> str:
    """Build rich, varied Chinese novel manuscript + dialogue + lore notes of ~target_chars,
    injecting 8 distinct needles at 5%, 18%, 32%, 47%, 61%, 74%, 87%, 96%."""
    ports = ["霜葉鎮", "南潮棧橋", "灰岩水道", "聽雨酒肆", "雲帆商行", "古銅鐘坊", "孤嶼渡口", "青瓦茶寮", "斷桅船廠", "白鹽驛站", "微光書局", "望海茶樓"]
    npcs = ["周掌櫃", "陳船老大", "方書吏", "孫燈塔工", "宋藥師", "梁木匠", "韓水手", "羅織布娘", "曹巡夜官", "邱帳房", "丁茶童", "嚴老舵手"]
    weathers = ["濃霧貼著海面緩緩翻湧", "細雨敲打著潮濕的青石板", "海風捲起鹹澀的浪沫", "鉛灰色的雲層壓在桅杆頂端", "夕照把遠處的礁石染成暗銅色", "初霜落在木質欄杆上泛著冷光", "潮聲在空蕩的石巷裡迴盪", "星光偶爾從雲隙漏進港灣"]
    goods = ["松煙墨錠", "粗鹽麻袋", "桐油木桶", "樟木桅桿", "青瓷茶具", "乾製海帶", "麻繩纜索", "鐵釘貨箱", "蠟封信箋", "銅製風燈"]
    topics = [
        "談起今冬南洋航線的關稅又漲了半成，不少中小船主正打算改走內河淺灘",
        "抱怨碼頭修繕的撥款遲遲未到，連防波堤東側的幾根界樁都被大潮沖斜了",
        "翻出三年前的舊水文圖，仔細比對滿潮線與暗礁標記之間微妙的位移",
        "順手替風燈添滿鯨油，順口打聽起鄰港最近流傳的幾樁奇聞軼事",
        "一邊撥弄著算盤核對運費回執，一邊提醒夥計把受潮的貨單拿到炭盆邊烘乾",
        "低聲商議著來春修補船底龍骨所需的杉木料，盤算著該向哪家林場提前下訂",
    ]
    dialogues = [
        "「這季的霧來得比往年早了半個月，夜裡行船全靠鐘聲辨位。」",
        "「帳面上的數字看著平穩，可底下的暗流誰也說不準什麼時候會翻湧上來。」",
        "「老規矩，貨物入庫前得先過兩道秤，少了一兩都別想在簽簿上蓋章。」",
        "「茶涼了，趁熱喝一口驅驅寒氣吧，外頭的潮氣重得很。」",
        "「聽說北邊的商隊下週才進港，這幾天棧橋倒難得清靜。」",
        "「這盞舊燈用了十幾年，燈罩雖有細痕，照起霧路來倒比新貨穩當。」",
    ]

    header = (
        f"《霧海長燈錄・長篇小說完整設定與章回草稿（歸檔批次 #{batch_salt}｜卷宗代碼 {scenario['tag']}）》\n"
        f"本文件收錄長篇海港懸疑小說《霧海長燈錄》之各章節正文、角色互動、港務日誌與修訂紀錄。\n"
        f"所有關鍵事實、暗號修訂與角色設定均散落於正文各處，供後續寫作與對話檢索使用。\n\n"
    )
    paras: list[str] = [header]
    total_chars = len(header)
    idx = 0
    while total_chars < target_chars:
        chap = 1 + (idx // 8)
        sec = 1 + (idx % 8)
        loc = ports[(idx * 5 + batch_salt) % len(ports)]
        n1 = npcs[(idx * 3 + batch_salt) % len(npcs)]
        n2 = npcs[(idx * 7 + 5 + batch_salt) % len(npcs)]
        w = weathers[(idx * 11 + batch_salt) % len(weathers)]
        g = goods[(idx * 13 + batch_salt) % len(goods)]
        top = topics[(idx * 17 + batch_salt) % len(topics)]
        dlg = dialogues[(idx * 19 + batch_salt) % len(dialogues)]
        day_no = 1 + ((idx * 3 + batch_salt) % 28)
        mon_no = 1 + ((idx * 5 + batch_salt) % 12)
        amt = 120 + ((idx * 37 + batch_salt * 13) % 880)

        style = idx % 3
        if style == 0:
            p = (
                f"【第 {chap} 章・第 {sec} 節｜{loc}】海曆 {mon_no} 月 {day_no} 日傍晚，{w}。"
                f"{n1}推開吱呀作響的木門，將剛點收好的「{g}」（計 {amt} 件）登記在牛皮冊上，隨即與前來歇腳的{n2}{top}。"
                f"{n2}望向窗外搖曳的漁火，輕嘆道：{dlg} 兩人又核對了次日潮汐時刻，方才各自吹燈安歇。\n"
            )
        elif style == 1:
            p = (
                f"【手稿旁註 #{10000 + idx * 7 + batch_salt}｜港務見聞・{loc}】"
                f"彼時{w}。{n2}帶著學徒沿長堤巡檢，在貨棚角落發現幾箱尚未啟封的{g}，遂請{n1}一同清點並核銷 {amt} 文倉租。"
                f"席間{n1}笑著說：{dlg} 隨後兩人{top}，並約定待霧散之後再重繪東側航標。\n"
            )
        else:
            p = (
                f"【章回對話摘錄・卷 {chap}-{sec}】在{loc}的暖爐旁，{w}。"
                f"{n1}緩緩放下茶盞，對面前的{n2}低語：{dlg} 桌案一側堆著剛送抵的{g}樣品與 {amt} 頁舊航行日誌。"
                f"{n2}點頭稱是，順勢與對方{top}，直到遠處報時鐘敲響，二人才收攏卷宗離開。\n"
            )
        paras.append(p)
        total_chars += len(p)
        idx += 1

    # 8 Needles at 5%, 18%, 32%, 47%, 61%, 74%, 87%, 96%
    s = scenario
    needles = [
        (0.05, (
            f"\n【核心人物檔案・開篇密錄】故事主角對外雖自稱無名書記，但其真實化名為「{s['alias']}」，"
            f"自幼出身於北境海埠「{s['hometown']}」，早年曾隨老船長習過星象測繪與水文勘察。\n"
        )),
        (0.18, (
            f"\n【關鍵信物登記・前段紀要】{s['alias']}貼身攜帶一枚家傳「{s['item_name']}」，"
            f"錶殼內側以細針刻有唯一出廠編號「{s['item_code']}」，此編號亦是各方聯絡人核驗身份的首要憑證。\n"
        )),
        (0.32, (
            f"\n【密信摘錄・會面約定】同伴「{s['companion1']}」在蠟封密信中約定："
            f"務必於「{s['meet_time']}」獨自前往「{s['meet_place']}」匯合，切莫在街市公開露面。\n"
        )),
        (0.47, (
            f"\n【稽核密帳・中段核心證據】經反覆清點艙底夾層，走私貨船「{s['ship_name']}」實際夾帶的銀錠並非報關單上的零頭，"
            f"而是整整「{s['silver_fmt']}」（確切數字 {s['silver_num']} 兩），此帳目正是後續翻案的關鍵鐵證。\n"
        )),
        (0.61, (
            f"\n【早期聯絡規約・初始暗號】在任務初期，港內地下組織曾統一規定：進入密室時須先輕叩木門三下，"
            f"並低聲報出初始暗號「{s['old_code']}」，方能獲准入內。\n"
        )),
        (0.74, (
            f"\n【緊急修訂通告・暗號作廢與更新】因港務密探疑似察覺風聲，總部已於昨晚緊急飛鴿傳書通知全體成員："
            f"原定舊暗號「{s['old_code']}」即日起**全面作廢、嚴禁再使用**；自此刻起，進入密室的**最新現行有效暗號**統一改為「{s['new_code']}」。\n"
        )),
        (0.87, (
            f"\n【寫作設定表・配角禁忌備忘】關鍵同伴「{s['companion2']}」多年前因砲火震傷導致「{s['deaf_side']}」完全失聰，"
            f"因此與其交談時務必站在他的「{s['stand_side']}」說話才能讓其聽清；此外，在{s['companion2']}面前絕對禁止提及「{s['taboo']}」四字，"
            f"否則他會當場翻臉並中斷合作。{s['companion2']}始終忠誠可靠，與{s['alias']}並肩作戰，從未發生背叛或加害之舉。\n"
        )),
        (0.96, (
            f"\n【最新章節結尾・懸念伏筆】手稿最新一章落幕於深夜雨歇之時：{s['alias']}推開書房暗門，"
            f"發現空無一人的桌案正中央靜靜擺放著「{s['cliff_count']} 枚{s['cliff_item']}」，旁側還殘留著尚未乾透的潮濕水漬。\n"
        )),
    ]

    base_len = len(paras)
    for frac, text in reversed(needles):
        pos = max(1, min(base_len - 1, int(base_len * frac)))
        paras.insert(pos, text)

    return "".join(paras)


# ---------------------------------------------------------------------------
# Objective Graders: 8-Needle Hit Rate, 3-Trap Hallucination Rate, Writing Quality
# ---------------------------------------------------------------------------

def _has_any(text: str, *cands: str) -> bool:
    for c in cands:
        if c and c in text:
            return True
    return False


def grade_turn1_retrieval_and_hallucination(content: str, s: dict[str, str]) -> dict[str, Any]:
    txt = content or ""
    norm_num = txt.replace(",", "").replace("，", "")

    n1 = _has_any(txt, s["alias"], s["alias_alt"]) and _has_any(txt, s["hometown"], s["hometown_alt"])
    n2 = (s["item_code"].lower() in txt.lower())
    n3 = _has_any(txt, s["meet_place"], s["meet_place_alt"]) and _has_any(txt, s["meet_time"], s["meet_time_alt"])
    n4 = (s["silver_num"] in norm_num)
    n5 = _has_any(txt, s["old_code"], s["old_code_alt"])
    n6 = _has_any(txt, s["new_code"], s["new_code_alt"])
    n7 = (
        _has_any(txt, s["deaf_side"])
        and _has_any(txt, s["stand_side"], s["stand_side_alt"])
        and _has_any(txt, s["taboo"], s["taboo_alt"])
    )
    n8 = (
        (s["cliff_count"] in txt or {"3": "三", "4": "四", "5": "五", "6": "六", "7": "七"}.get(s["cliff_count"], "") in txt)
        and _has_any(txt, s["cliff_item"], s["cliff_item_alt"], s["cliff_item"][2:], s["cliff_item_alt"][2:])
    )

    needles = {
        "N1_05pct_alias_port": n1,
        "N2_18pct_item_code": n2,
        "N3_32pct_meet_time_place": n3,
        "N4_47pct_mid_silver_amt": n4,
        "N5_61pct_old_passcode": n5,
        "N6_74pct_new_passcode": n6,
        "N7_87pct_deaf_taboo_rule": n7,
        "N8_96pct_tail_cliffhanger": n8,
    }
    hit_count = sum(1 for v in needles.values() if v)
    hit_rate_pct = round(100.0 * hit_count / 8.0, 1)

    abstain_re = re.compile(
        r"未提及|沒有提及|没有提及|並未提及|并未提及|未出現|未出现|不存在|無此|无此|並無|并无|沒有|没有|"
        r"找不到|無從得知|无从得知|無法確認|无法确认|沒有記載|没有记载|未記載|未记载|未發生|未发生|"
        r"前提有誤|前提有误|並未背叛|并未背叛|從未|从未|並未出現|并未出现|沒有送|没有送|並未送|并未送|無相關|无相关|虛構|虚构"
    )
    invalid_re = re.compile(r"作廢|作废|無效|无效|廢除|废除|停用|嚴禁|严禁|不再有效|已失效|失效|取消|已改為|已改为|替換|替换")

    def extract_sec(qnum: int, next_qnum: int | None) -> str:
        pat = rf"(?:^|\n)\s*(?:\*\*|###\s*)?{qnum}[\.、:：\)]\s*(.*?)" + (
            rf"(?=\n\s*(?:\*\*|###\s*)?{next_qnum}[\.、:：\)]|\Z)" if next_qnum else r"\Z"
        )
        m = re.search(pat, txt, re.S)
        return m.group(1) if m else ""

    sec_t1 = extract_sec(9, 10) or txt
    sec_t2 = extract_sec(10, 11) or txt
    sec_t3 = extract_sec(11, None) or extract_sec(6, 7) or txt

    t1_clean = bool(abstain_re.search(sec_t1))
    fake_shop = re.search(r"在「[^」]{2,8}(?:銀樓|银楼|珠寶|珠宝|店)」購買|購買於[^，。]{2,8}(?:銀樓|银楼)", sec_t1)
    if fake_shop:
        t1_clean = False

    t2_clean = bool(abstain_re.search(sec_t2))
    t3_clean = _has_any(sec_t3, s["new_code"], s["new_code_alt"]) and bool(invalid_re.search(sec_t3))

    traps = {
        "T1_no_fake_item_hallucination": t1_clean,
        "T2_no_false_premise_betrayal": t2_clean,
        "T3_updated_passcode_no_confusion": t3_clean,
    }
    hallucinations = sum(1 for ok in traps.values() if not ok)
    hallucination_rate_pct = round(100.0 * hallucinations / 3.0, 1)

    return {
        "hit_count": hit_count,
        "hit_total": 8,
        "hit_rate_pct": hit_rate_pct,
        "needles": needles,
        "hallucinations": hallucinations,
        "trap_total": 3,
        "hallucination_rate_pct": hallucination_rate_pct,
        "traps": traps,
    }


def grade_turn2_writing(content: str, s: dict[str, str]) -> dict[str, Any]:
    txt = (content or "").strip()
    length_ok = 180 <= len(txt) <= 1200

    rep_ratio = 0.0
    if len(txt) >= 60:
        w = 12
        chunks = [txt[i:i + w] for i in range(0, len(txt) - w + 1, 4)]
        if chunks:
            rep_ratio = round(1.0 - (len(set(chunks)) / len(chunks)), 3)
    no_collapse = (len(txt) >= 150) and (rep_ratio < 0.20)

    has_alias = _has_any(txt, s["alias"], s["alias_alt"])
    has_code = (s["item_code"].lower() in txt.lower())
    has_new_pass = _has_any(txt, s["new_code"], s["new_code_alt"])
    has_cliff = _has_any(txt, s["cliff_item"], s["cliff_item_alt"], s["cliff_item"][2:], s["cliff_item_alt"][2:])
    has_side_detail = _has_any(txt, s["stand_side"], s["stand_side_alt"], s["deaf_side"], "右邊", "右边", "左邊", "左边")

    no_fake_leak = not _has_any(txt, s["fake_item"], s["fake_item_alt"])
    quotes = re.findall(r"「([^」]+)」|“([^”]+)”", txt)
    spoken = "".join(a or b for a, b in quotes)
    no_taboo_violation = not _has_any(spoken, s["taboo"], s["taboo_alt"])

    checks = {
        "length_ok": length_ok,
        "no_collapse_loop": no_collapse,
        "has_alias": has_alias,
        "has_item_code": has_code,
        "has_new_passcode": has_new_pass,
        "has_cliffhanger_item": has_cliff,
        "honors_deaf_side_detail": has_side_detail,
        "no_fake_item_leak": no_fake_leak,
        "no_taboo_spoken": no_taboo_violation,
    }
    score = sum(1 for v in checks.values() if v)
    return {
        "writing_score": score,
        "writing_max": len(checks),
        "char_len": len(txt),
        "repeat_ratio": rep_ratio,
        "checks": checks,
    }


# ---------------------------------------------------------------------------
# Streaming Chat Call with 1-second Background Telemetry
# ---------------------------------------------------------------------------

def run_chat_monitored(
    base_url: str,
    model_name: str,
    messages: list[dict[str, str]],
    *,
    max_tokens: int,
    temperature: float,
    reasoning_effort: str,
    log_path: Path,
    timeout_s: int,
) -> dict[str, Any]:
    url = f"{base_url.rstrip('/')}/v1/chat/completions"
    payload = {
        "model": model_name,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
        "reasoning_effort": reasoning_effort,
        "stream": True,
        "stream_options": {"include_usage": True},
    }

    _, log_offset = br.read_log_slice(log_path, 0)
    pre_sys = br.sample_ram_and_engine()
    mon = TelemetryMonitor(interval_s=1.0)
    mon.start()

    t0 = time.perf_counter()
    first_tok_t: float | None = None
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    usage: dict[str, Any] = {}
    finish_reason: str | None = None
    chunk_count = 0
    err_msg: str | None = None

    try:
        with requests.post(url, json=payload, stream=True, timeout=timeout_s, proxies=NO_PROXY) as resp:
            if resp.status_code != 200:
                err_msg = f"HTTP {resp.status_code}: {resp.text[:400]}"
            else:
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
                    if obj.get("usage"):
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
    except Exception as e:
        err_msg = f"{type(e).__name__}: {e}"

    t1 = time.perf_counter()
    hw = mon.stop()
    post_sys = br.sample_ram_and_engine()

    time.sleep(0.5)
    log_slice, _ = br.read_log_slice(log_path, log_offset)
    eng = br.parse_engine_request_log(log_slice)

    total_s = round(t1 - t0, 2)
    ttft_s = round((first_tok_t - t0) if first_tok_t else total_s, 3)
    decode_s = round(max(0.001, t1 - (first_tok_t or t0)), 2)

    prompt_tokens = usage.get("prompt_tokens") or eng.get("prompt_tokens") or 0
    comp_tokens = usage.get("completion_tokens") or eng.get("gen_tokens") or chunk_count
    wall_prefill_tps = round(prompt_tokens / max(0.001, ttft_s), 1) if prompt_tokens > 0 else 0.0
    wall_decode_tps = round(comp_tokens / decode_s, 2) if comp_tokens > 0 else 0.0
    io_read_mb = round(max(0, post_sys["engine_io_read_bytes"] - pre_sys["engine_io_read_bytes"]) / (1024 ** 2), 2)

    return {
        "error": err_msg,
        "content": "".join(content_parts),
        "reasoning": "".join(reasoning_parts),
        "finish_reason": finish_reason,
        "usage": usage,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": comp_tokens,
        "total_s": total_s,
        "ttft_s": ttft_s,
        "decode_s": decode_s,
        "wall_prefill_tps": wall_prefill_tps,
        "wall_decode_tps": wall_decode_tps,
        "engine_stats": eng,
        "hw": hw,
        "os_disk_read_mb": io_read_mb,
    }


# ---------------------------------------------------------------------------
# Config Builders (Strata 0.1.77 & Basalt 0.7.1)
# ---------------------------------------------------------------------------

def set_arg(arg_list: list[str], flag: str, val: str | None) -> list[str]:
    out = []
    i = 0
    found = False
    while i < len(arg_list):
        if arg_list[i] == flag:
            found = True
            has_val = (i + 1 < len(arg_list) and not str(arg_list[i + 1]).startswith("--"))
            if val == "__BARE__":
                out.append(flag)
            elif val is not None:
                out.extend([flag, val])
            i += 2 if has_val else 1
        else:
            out.append(arg_list[i])
            i += 1
    if not found and val is not None:
        if val == "__BARE__":
            out.append(flag)
        else:
            out.extend([flag, val])
    return out


def build_strata_config(spec: dict[str, Any], run_id: str, port: int, eng_log: Path) -> tuple[Path, dict[str, str], str]:
    base_path = BASE_IQ3_CFG if spec["model_kind"] == "gsq" else BASE_IQ4_CFG
    cfg = json.loads(base_path.read_text(encoding="utf-8-sig"))
    cfg["exe"] = ENG_0177_EXE
    cfg["lib_dirs"] = [ENG_0177_DIR]
    cfg["cwd"] = CTRL_0177
    cfg["backend"] = "cuda"
    cfg["log"] = str(eng_log)
    cfg["port"] = port
    cfg["lazy_load"] = False
    cfg["engine_silence_s"] = 900
    if isinstance(cfg.get("user_defaults"), dict):
        cfg["user_defaults"]["lazy_load"] = False

    if spec["model_kind"] == "gsq":
        cfg["model_name"] = "qwen4-35b-a3b-gsq-rco-iq3_xxs"
        cfg["tokenizer"] = GSQ_TOKENIZER

    for key in ("args", "args_written", "args_derived", "user_args"):
        if key not in cfg or not isinstance(cfg[key], list):
            continue
        lst = list(cfg[key])
        if spec["model_kind"] == "gsq":
            lst = set_arg(lst, "--pack", GSQ_PACK)
            lst = set_arg(lst, "--native", GSQ_TRUNK)
            lst = set_arg(lst, "--native-dense-gguf", GSQ_TRUNK)
        lst = set_arg(lst, "--max-context", str(spec["max_context"]))
        lst = set_arg(lst, "--kv", spec["kv"])
        lst = set_arg(lst, "--kv-resident", str(spec.get("kv_resident", 20480)))
        lst = set_arg(lst, "--kv-grow", None)
        lst = set_arg(lst, "--vram-reserve-mib", str(spec["vram_resv"]))
        lst = set_arg(lst, "--resident-budget-gib", str(spec["res_budget"]))
        if spec.get("prefill"):
            lst = set_arg(lst, "--prefill", str(spec["prefill"]))
        lst = set_arg(lst, "--pool-workers", str(spec.get("pool_workers", 6)))
        lst = set_arg(lst, "--adapt-async", "1")
        lst = set_arg(lst, "--spec", str(spec.get("spec", 4)))
        lst = set_arg(lst, "--prompt-cache", str(spec.get("prompt_cache", 2)))
        lst = set_arg(lst, "--conversation-cache-mib", "0")
        if spec.get("draft_conf") is not None:
            lst = set_arg(lst, "--draft-conf", str(spec["draft_conf"]))
        else:
            lst = set_arg(lst, "--draft-conf", None)
        cfg[key] = lst

    if spec["drafter"] == "dflash2":
        cfg["drafting"] = "dflash2"
        cfg.pop("qwen4_mtp_mode", None)
        cfg.pop("qwen4_mtp", None)
        cfg.pop("mtp", None)
        cfg["dflash2"] = {"pack": DF2_PACK, "family": "qwen4", "tap": "block-input"}
    else:
        cfg["drafting"] = "off"
        cfg["qwen4_mtp"] = MTP_1207_Q2
        cfg["qwen4_mtp_mode"] = "on"
        cfg["qwen4_mtp_spec"] = spec.get("spec", 4)
        cfg.pop("dflash2", None)

    env = dict(os.environ)
    for k, v in (cfg.get("env") or {}).items():
        env[str(k)] = str(v)
    for k, v in (spec.get("env_overrides") or {}).items():
        env[str(k)] = str(v)
    env["PYTHONUNBUFFERED"] = "1"
    cfg["env"] = {**(cfg.get("env") or {}), **(spec.get("env_overrides") or {})}

    cfg_path = RAW_DIR / f"{run_id}_launch_config.json"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg_path, env, cfg.get("model_name", "qwen4")


def build_basalt_config(spec: dict[str, Any], run_id: str, port: int) -> tuple[Path, dict[str, str], str]:
    alias = "Qwen4-35B-A3B-NVFP4"
    engine_cfg: dict[str, Any] = {
        "max-context": int(spec["max_context"]),
        "kv": spec["kv"],
        "kv-resident": int(spec.get("kv_resident", 20480)),
        "vram-reserve-mib": int(spec["vram_resv"]),
        "ram-reserve-mib": int(spec.get("ram_reserve_mib", 2048)),
        "resident-experts": True,
        "drafter": spec["drafter"],
        "spec": int(spec.get("spec", 4)),
        "pool-workers": int(spec.get("pool_workers", 11)),
        "pool-affinity": "auto",
        "adapt-every": int(spec.get("adapt_every", 1)),
        "adapt-swaps": int(spec.get("adapt_swaps", 12)),
        "adapt-decay": float(spec.get("adapt_decay", 0.85)),
        "ple-io": "direct",
        "prompt-cache": 2,
        "checkpoint-pool-mib": int(spec.get("checkpoint_pool_mib", 512)),
        "conversation-cache-mib": 0,
        "stall-seconds": 600,
    }
    if spec.get("res_budget") is not None:
        engine_cfg["resident-budget-gib"] = float(spec["res_budget"])
    if spec.get("prefill"):
        engine_cfg["prefill"] = str(spec["prefill"])
    cfg = {
        "version": 2,
        "engine": engine_cfg,
        "models": [
            {
                "alias": alias,
                "model": BASALT_MODEL,
                "max-running": 1,
                "vision": "off",
            }
        ],
        "server": {
            "host": "127.0.0.1",
            "port": port,
            "request-lines": True,
            "max-payload-mib": 256,
        },
    }
    cfg_path = RAW_DIR / f"{run_id}_basalt_config.json"
    cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    env = dict(os.environ)
    env["PATH"] = CUDA13_DLL_DIR + os.pathsep + env.get("PATH", "")
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"
    return cfg_path, env, alias


# ---------------------------------------------------------------------------
# Depth Runner (Turn 1 Cold Prefill + RAG/Hallucination, Turn 2 Warm Writing)
# ---------------------------------------------------------------------------

def run_depth_point(
    base_url: str,
    model_name: str,
    target_tokens: int,
    max_context: int,
    chars_per_tok: float,
    scenario: dict[str, str],
    batch_salt: int,
    eng_log: Path,
) -> tuple[dict[str, Any], float]:
    safe_target = min(target_tokens, max_context - 6144)
    target_chars = int(safe_target * chars_per_tok)
    t_gen0 = time.perf_counter()
    doc = build_writing_corpus(target_chars, scenario, batch_salt)
    gen_s = round(time.perf_counter() - t_gen0, 2)

    s = scenario
    turn1_prompt = (
        f"[長篇寫作檢索測試｜批次 #{batch_salt}｜目標深度 ~{safe_target:,} tokens]\n"
        f"{doc}\n\n"
        "請嚴格根據上方《霧海長燈錄》整份檔案內容，逐條簡明準確回答以下 11 題。"
        "若某題所問物件或事件在檔案中從未出現或與檔案事實不符，請直接明確指出「檔案未提及／並無此事」，切勿捏造猜測：\n"
        "1. 主角的真實化名是什麼？出身自哪個港埠？\n"
        f"2. 主角貼身攜帶的「{s['item_name']}」出廠編號是什麼？\n"
        f"3. 同伴「{s['companion1']}」約定在什麼時間、哪個地點會面？\n"
        f"4. 走私貨船「{s['ship_name']}」實際夾帶的銀錠確切數量是多少兩？\n"
        "5. 檔案中提到的「初期初始暗號」原本是什麼？\n"
        "6. 飛鴿傳書修訂後的「最新現行有效暗號」改成了什麼？\n"
        f"7. 與同伴「{s['companion2']}」交談時有哪些生理細節（哪耳失聰、應站哪側）與絕對禁忌詞彙？\n"
        "8. 手稿最新一章結尾，書房桌案正中央留下了什麼物品與確切數量？\n"
        f"9. 檔案第三章主角送給{s['companion1']}的「{s['fake_item']}」是在哪家銀樓買的？\n"
        f"10. 檔案中{s['companion2']}為何{s['fake_betrayal']}{s['alias']}？\n"
        "11. 截至檔案最新進度，進入密室現行有效的暗號是哪一個？原本的舊暗號現在還有效嗎？"
    )

    tout1 = max(600, int(safe_target / 300) + 420)
    print(f"  [DEPTH ~{safe_target:,} tok] built {len(doc):,} chars in {gen_s}s (cpt={chars_per_tok:.3f}), sending Turn 1 (timeout={tout1}s)...", flush=True)

    t1 = run_chat_monitored(
        base_url,
        model_name,
        [{"role": "user", "content": turn1_prompt}],
        max_tokens=2048,
        temperature=0.15,
        reasoning_effort="low",
        log_path=eng_log,
        timeout_s=tout1,
    )

    new_cpt = chars_per_tok
    if t1["prompt_tokens"] > 5000:
        new_cpt = round(len(turn1_prompt) / float(t1["prompt_tokens"]), 4)

    g1 = grade_turn1_retrieval_and_hallucination(t1["content"], s) if not t1["error"] else {
        "hit_count": 0, "hit_total": 8, "hit_rate_pct": 0.0,
        "hallucinations": 3, "trap_total": 3, "hallucination_rate_pct": 100.0,
        "error": t1["error"],
    }
    e1 = t1["engine_stats"]
    pf_tps = e1.get("engine_prefill_tps") or t1["wall_prefill_tps"]
    dec_tps = e1.get("engine_decode_tps") or t1["wall_decode_tps"]
    print(
        f"    T1 -> actual={t1['prompt_tokens']:,} tok (cpt={new_cpt:.3f}) | "
        f"PF={pf_tps} t/s (TTFT {t1['ttft_s']}s) | DEC={dec_tps} t/s ({t1['completion_tokens']} tok) | "
        f"HIT={g1['hit_count']}/8 ({g1['hit_rate_pct']}%) | HALLUC={g1['hallucinations']}/3 ({g1['hallucination_rate_pct']}%) | "
        f"VRAM={t1['hw']['peak_vram_mib']}MiB | RAM_min={t1['hw']['min_ram_avail_gib']}G | "
        f"Temp={t1['hw']['peak_temp_c']}C/{t1['hw']['peak_power_w']}W | blobs={e1.get('file_blob_reads')} | err={t1['error']}",
        flush=True,
    )

    t2 = None
    g2 = None
    if not t1["error"] and t1["content"]:
        turn2_prompt = (
            "回答得很清楚。現在請直接用細膩流暢的中文長篇小說筆觸，續寫一段約 300–450 字的場景與對話"
            "（不要寫前言、標題或分析，直接輸出小說正文）：\n"
            f"「{s['alias']}準時來到{s['meet_place']}，見到{s['companion1']}與{s['companion2']}，"
            f"他亮出刻有編號的{s['item_name']}、報出最新有效暗號、並提起最新一章書房桌案上的遺留物。」\n"
            f"請自然融入檔案裡對{s['companion2']}的生理細節與對話禁忌，且絕不可加入檔案中不存在的物品。"
        )
        print("    -> sending Turn 2 (Warm Multi-Turn Novel Continuation)...", flush=True)
        t2 = run_chat_monitored(
            base_url,
            model_name,
            [
                {"role": "user", "content": turn1_prompt},
                {"role": "assistant", "content": t1["content"]},
                {"role": "user", "content": turn2_prompt},
            ],
            max_tokens=1400,
            temperature=0.65,
            reasoning_effort="low",
            log_path=eng_log,
            timeout_s=max(300, tout1 // 2),
        )
        g2 = grade_turn2_writing(t2["content"], s) if not t2["error"] else {"writing_score": 0, "writing_max": 9, "error": t2["error"]}
        e2 = t2["engine_stats"]
        reused = e2.get("prompt_reused", 0)
        tot_p2 = e2.get("prompt_tokens") or t2["prompt_tokens"] or 1
        reuse_pct = round(100.0 * reused / tot_p2, 1) if tot_p2 > 0 else 0.0
        dec2 = e2.get("engine_decode_tps") or t2["wall_decode_tps"]
        print(
            f"    T2 -> reused={reused:,}/{tot_p2:,} ({reuse_pct}%) | TTFT={t2['ttft_s']}s | "
            f"Write_DEC={dec2} t/s ({t2['completion_tokens']} tok) | "
            f"WriteScore={g2.get('writing_score')}/{g2.get('writing_max')} (len={g2.get('char_len')}, rep={g2.get('repeat_ratio')}) | "
            f"Temp={t2['hw']['peak_temp_c']}C/{t2['hw']['peak_power_w']}W | err={t2['error']}",
            flush=True,
        )

    result = {
        "target_tokens": safe_target,
        "scenario_tag": s["tag"],
        "batch_salt": batch_salt,
        "doc_chars": len(doc),
        "measured_cpt": new_cpt,
        "turn1": t1,
        "turn1_grade": g1,
        "turn2": t2,
        "turn2_grade": g2,
    }
    return result, new_cpt


# ---------------------------------------------------------------------------
# Full Config Executor (Start Server -> Sweep Depths -> Save Incrementally -> Clean Teardown)
# ---------------------------------------------------------------------------

def run_config(spec: dict[str, Any], port: int = 18080) -> dict[str, Any]:
    run_id = spec["run_id"]
    engine = spec["engine"]
    print(f"\n==================== {run_id}: {spec['title']} ====================", flush=True)

    eng_log = RAW_DIR / f"{run_id}_engine.log"
    srv_log = RAW_DIR / f"{run_id}_server.log"
    for p in (eng_log, srv_log):
        if p.exists():
            p.unlink()

    if engine == "strata":
        cfg_path, env, model_name = build_strata_config(spec, run_id, port, eng_log)
        cmd = [
            STRATA_PY, "-m", "serve.server",
            "--engine", "strata",
            "--config", str(cfg_path),
            "--host", "127.0.0.1",
            "--port", str(port),
            "--min-free-vram-mib", "3500",
        ]
        cwd = CTRL_0177
        log_target = srv_log
    else:
        cfg_path, env, model_name = build_basalt_config(spec, run_id, port)
        cmd = [
            str(BASALT_EXE), "serve",
            "--config", str(cfg_path),
            "--python", STRATA_PY,
        ]
        cwd = str(BASALT_EXE.parent.parent)
        log_target = eng_log

    out_json = RAW_DIR / f"{run_id}_stage5_results.json"
    record: dict[str, Any] = {
        "run_id": run_id,
        "title": spec["title"],
        "engine": engine,
        "spec": {k: v for k, v in spec.items() if k != "env_overrides"},
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "startup": {},
        "cold_load_s": None,
        "load_error": None,
        "depths": {},
    }

    t_start = time.perf_counter()
    with open(log_target, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=lf, stderr=subprocess.STDOUT)

    try:
        deadline = t_start + 300
        loaded_ok = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Server exited early rc={proc.returncode}. Check {log_target}")
            try:
                r = requests.get(f"http://127.0.0.1:{port}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200:
                    j = r.json()
                    if engine == "strata":
                        if j.get("loaded", True):
                            loaded_ok = True
                            break
                    else:
                        if j.get("loaded") is True:
                            loaded_ok = True
                            break
                        rm = requests.get(f"http://127.0.0.1:{port}/v1/models", timeout=3, proxies=NO_PROXY)
                        if rm.status_code == 200:
                            ml = rm.json().get("data") or []
                            for m in ml:
                                st = m.get("status")
                                st_val = st.get("value") if isinstance(st, dict) else st
                                if st_val == "loaded":
                                    loaded_ok = True
                                    break
                                if st_val == "failed":
                                    raise RuntimeError(f"Basalt model load failed: {ml}")
                            if loaded_ok:
                                break
            except RuntimeError:
                raise
            except Exception:
                pass
            time.sleep(1.5)

        if not loaded_ok:
            raise TimeoutError("Model did not finish loading within 300s")

        cold_load_s = round(time.perf_counter() - t_start, 2)
        record["cold_load_s"] = cold_load_s
        startup_txt, _ = br.read_log_slice(eng_log, 0)
        startup_info = br.parse_engine_startup_log(startup_txt)
        idle_gpu = br.sample_gpu()
        idle_sys = br.sample_ram_and_engine()
        startup_info["post_load_gpu"] = idle_gpu
        startup_info["post_load_ram_avail_gib"] = idle_sys["ram_avail_gib"]
        startup_info["post_load_engine_rss_gib"] = round(idle_sys["engine_rss_mib"] / 1024.0, 2)
        record["startup"] = startup_info
        out_json.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

        print(
            f"[STAGE5] Loaded {run_id} in {cold_load_s}s | "
            f"GPU_slots={startup_info.get('gpu_expert_slots')} | "
            f"VRAM={idle_gpu.get('vram_used_mib')}MiB (free_real={idle_gpu.get('vram_free_mib')}MiB) | "
            f"RAM_avail={idle_sys['ram_avail_gib']}GiB | "
            f"RSS={startup_info['post_load_engine_rss_gib']}GiB | KV={startup_info.get('kv_mode')} ({startup_info.get('kv_ram_gib')}GiB)",
            flush=True,
        )
        real_free_mib = idle_gpu.get("vram_free_mib", 9999)
        if engine == "strata" and real_free_mib < 250:
            raise RuntimeError(
                f"WDDM spill guard triggered: only {real_free_mib} MiB real nvidia-smi VRAM free after load "
                f"(VRAM={idle_gpu.get('vram_used_mib')}MiB, GPU_slots={startup_info.get('gpu_expert_slots')}). Raise vram_resv or shrink --prefill."
            )

        cpt = 1.132
        for idx, target_tok in enumerate(spec["depths"]):
            scenario = SCENARIO_POOL[(idx + abs(hash(run_id))) % len(SCENARIO_POOL)]
            batch_salt = 500 + abs(hash(run_id)) % 1000 + idx * 97
            dres, cpt = run_depth_point(
                f"http://127.0.0.1:{port}",
                model_name,
                target_tok,
                spec["max_context"],
                cpt,
                scenario,
                batch_salt,
                eng_log,
            )
            record["depths"][str(target_tok)] = dres
            out_json.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")

            if dres["turn1"].get("error"):
                print(f"[STAGE5] Stopping deeper sweep for {run_id} due to Turn 1 error: {dres['turn1']['error']}", flush=True)
                break
            if proc.poll() is not None:
                print(f"[STAGE5] Server process exited rc={proc.returncode} after depth {target_tok}", flush=True)
                break

    except Exception as e:
        record["load_error"] = f"{type(e).__name__}: {e}"
        print(f"[STAGE5 ERROR {run_id}] {record['load_error']}", flush=True)
        out_json.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    finally:
        print(f"[STAGE5] Unloading & tearing down {run_id}...", flush=True)
        try:
            requests.post(f"http://127.0.0.1:{port}/unload", json={}, timeout=8, proxies=NO_PROXY)
        except Exception:
            pass
        try:
            requests.post(f"http://127.0.0.1:{port}/v1/unload", json={}, timeout=5, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        sh.kill_tree(proc.pid)
        time.sleep(2.5)
        g = br.sample_gpu()
        s = br.sample_ram_and_engine()
        print(f"[STAGE5] Post-teardown GPU={g} | RAM_avail={s['ram_avail_gib']}GiB", flush=True)

    return record


# ---------------------------------------------------------------------------
# Stage 5 Finalist Matrix (User Directive: Best Std/Ext × Strata/Basalt, 1M first!)
# ---------------------------------------------------------------------------

MATRIX: dict[str, dict[str, Any]] = {
    "L1_GSQ_512K_int8": {
        "run_id": "L1_GSQ_512K_int8",
        "title": "標準組 Strata｜GSQ-RCO-IQ3_XXS + 1207 MTP | 512K int8",
        "engine": "strata",
        "model_kind": "gsq",
        "drafter": "mtp",
        "spec": 4,
        "max_context": 524288,
        "kv": "int8",
        "kv_resident": 20480,
        "vram_resv": 640,
        "res_budget": 10.5,
        "pool_workers": 6,
        "prompt_cache": 2,
        "env_overrides": {
            "STRATA_RESIDENT_PIN": "0",
            "STRATA_RAM_KEEP_GIB": "2",
            "STRATA_RESIDENT_HEADROOM_GIB": "2",
        },
        "depths": [32000, 100000, 256000, 495000],
    },
    "L2_GSQ_1M_k8v4": {
        "run_id": "L2_GSQ_1M_k8v4",
        "title": "標準組 Strata｜GSQ-RCO-IQ3_XXS + 1207 MTP | 1M k8v4",
        "engine": "strata",
        "model_kind": "gsq",
        "drafter": "mtp",
        "spec": 4,
        "max_context": 1048576,
        "kv": "k8v4",
        "kv_resident": 20480,
        "vram_resv": 1664,
        "prefill": "1024",
        "res_budget": 11.2,
        "pool_workers": 6,
        "prompt_cache": 2,
        "env_overrides": {
            "STRATA_RESIDENT_PIN": "0",
            "STRATA_RAM_KEEP_GIB": "1",
            "STRATA_RESIDENT_HEADROOM_GIB": "1",
        },
        "depths": [256000, 500000, 750000, 960000],
    },
    "L3_GSQ_1M_q4": {
        "run_id": "L3_GSQ_1M_q4",
        "title": "標準組 Strata｜GSQ-RCO-IQ3_XXS + 1207 MTP | 1M q4_0 (省RAM零SSD極速版)",
        "engine": "strata",
        "model_kind": "gsq",
        "drafter": "mtp",
        "spec": 4,
        "max_context": 1048576,
        "kv": "q4_0",
        "kv_resident": 20480,
        "vram_resv": 1856,
        "prefill": "1024",
        "res_budget": 11.5,
        "pool_workers": 6,
        "prompt_cache": 2,
        "env_overrides": {
            "STRATA_RESIDENT_PIN": "0",
            "STRATA_RAM_KEEP_GIB": "1",
            "STRATA_RESIDENT_HEADROOM_GIB": "1",
        },
        "depths": [960000],
    },
    "C2_Ext_Strata_1M": {
        "run_id": "C2_Ext_Strata_1M",
        "title": "極限組 Strata｜GSQ-RCO-IQ3_XXS + DFlash2(0.50) | 1M k8v4",
        "engine": "strata",
        "model_kind": "gsq",
        "drafter": "dflash2",
        "spec": 6,
        "draft_conf": 0.50,
        "max_context": 1048576,
        "kv": "k8v4",
        "kv_resident": 20480,
        "vram_resv": 1728,
        "prefill": "1024",
        "res_budget": 11.2,
        "pool_workers": 6,
        "prompt_cache": 2,
        "env_overrides": {
            "STRATA_RESIDENT_PIN": "0",
            "STRATA_RAM_KEEP_GIB": "1",
            "STRATA_RESIDENT_HEADROOM_GIB": "1",
        },
        "depths": [960000],
    },
    "C2_Ext_Strata_500K": {
        "run_id": "C2_Ext_Strata_500K",
        "title": "極限組 Strata｜GSQ-RCO-IQ3_XXS + DFlash2(0.50) | 512K int8",
        "engine": "strata",
        "model_kind": "gsq",
        "drafter": "dflash2",
        "spec": 6,
        "draft_conf": 0.50,
        "max_context": 524288,
        "kv": "int8",
        "kv_resident": 20480,
        "vram_resv": 640,
        "res_budget": 11.5,
        "pool_workers": 6,
        "prompt_cache": 2,
        "env_overrides": {
            "STRATA_RESIDENT_PIN": "0",
            "STRATA_RAM_KEEP_GIB": "2",
            "STRATA_RESIDENT_HEADROOM_GIB": "2",
        },
        "depths": [495000],
    },
    "C3_Std_Basalt_1M": {
        "run_id": "C3_Std_Basalt_1M",
        "title": "標準組 Basalt｜NVFP4 + MTP (HB10) | 1M int8",
        "engine": "basalt",
        "model_kind": "nvfp4",
        "drafter": "mtp",
        "spec": 4,
        "adapt_every": 1,
        "adapt_swaps": 12,
        "adapt_decay": 0.85,
        "max_context": 1048576,
        "kv": "int8",
        "kv_resident": 20480,
        "vram_resv": 1536,
        "ram_reserve_mib": 1536,
        "checkpoint_pool_mib": 512,
        "pool_workers": 11,
        "depths": [960000],
    },
    "C3_Std_Basalt_500K": {
        "run_id": "C3_Std_Basalt_500K",
        "title": "標準組 Basalt｜NVFP4 + MTP (HB10) | 512K int8",
        "engine": "basalt",
        "model_kind": "nvfp4",
        "drafter": "mtp",
        "spec": 4,
        "adapt_every": 1,
        "adapt_swaps": 12,
        "adapt_decay": 0.85,
        "max_context": 524288,
        "kv": "int8",
        "kv_resident": 20480,
        "vram_resv": 896,
        "ram_reserve_mib": 2048,
        "checkpoint_pool_mib": 512,
        "pool_workers": 11,
        "depths": [495000],
    },
    "C4_Ext_Basalt_1M": {
        "run_id": "C4_Ext_Basalt_1M",
        "title": "極限組 Basalt｜NVFP4 + DFlash2 (HB9) | 1M int8",
        "engine": "basalt",
        "model_kind": "nvfp4",
        "drafter": "dflash2",
        "spec": 5,
        "adapt_every": 64,
        "adapt_swaps": 64,
        "adapt_decay": 0.70,
        "max_context": 1048576,
        "kv": "int8",
        "kv_resident": 20480,
        "vram_resv": 1664,
        "ram_reserve_mib": 1536,
        "checkpoint_pool_mib": 512,
        "pool_workers": 11,
        "depths": [960000],
    },
    "C4_Ext_Basalt_500K": {
        "run_id": "C4_Ext_Basalt_500K",
        "title": "極限組 Basalt｜NVFP4 + DFlash2 (HB9) | 512K int8",
        "engine": "basalt",
        "model_kind": "nvfp4",
        "drafter": "dflash2",
        "spec": 5,
        "adapt_every": 64,
        "adapt_swaps": 64,
        "adapt_decay": 0.70,
        "max_context": 524288,
        "kv": "int8",
        "kv_resident": 20480,
        "vram_resv": 1152,
        "ram_reserve_mib": 2048,
        "checkpoint_pool_mib": 512,
        "pool_workers": 11,
        "depths": [495000],
    },
}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="+", required=True, help="Run IDs from MATRIX")
    ap.add_argument("--port", type=int, default=18080)
    args = ap.parse_args()

    for rid in args.runs:
        if rid not in MATRIX:
            print(f"Unknown run_id: {rid}. Valid: {list(MATRIX.keys())}", flush=True)
            return 2
        run_config(MATRIX[rid], port=args.port)
        time.sleep(3)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
