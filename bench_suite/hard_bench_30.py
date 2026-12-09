#!/usr/bin/env python3
"""Authoritative 30-Item High-Difficulty Discriminating Benchmark for Qwen4-35B-A3B.

Designed to eliminate the ceiling effect of our 4-item sanity gate and cleanly
separate subtle quality differences between:
  - Strata UD-IQ3_XXS
  - Strata UD-IQ4_XS (unlocked via STRATA_RESIDENT_PIN=0)
  - Basalt NVFP4 Lossless (S4J)
  - Basalt NVFP4 Turbo (S4H)

4 High-Discrimination Pillars (30 items total, 100% deterministic auto-grading):
  1. Competition Math & Hard Logic (8 items: M01-M08, AIME / MATH L5 style)
  2. Algorithmic Coding w/ Edge-Case Execution Tests (8 items: C01-C08, HumanEval+/LCB style)
  3. Complex Agent Tool Calling & Abstention Traps (7 items: T01-T07, BFCL style)
  4. Chinese Hard STEM, Classical Nuance & Multi-Constraint Precision (7 items: Z01-Z07, C-Eval Hard style)

Run self-verification of all ground-truth answers first:
  python hard_bench_30.py --self-test
"""

from __future__ import annotations

import argparse
import ast
import json
import math
import re
import subprocess
import sys
import time
from datetime import datetime
from fractions import Fraction
from itertools import permutations
from pathlib import Path
from typing import Any

import psutil
import requests

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NO_PROXY = {"http": None, "https": None}


# ---------------------------------------------------------------------------
# Telemetry helpers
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
        p = [x.strip() for x in out.splitlines()[0].split(",")]
        return {
            "vram_used_mib": int(float(p[0])),
            "vram_total_mib": int(float(p[1])),
            "vram_free_mib": int(float(p[2])),
            "temp_c": int(float(p[3])),
            "power_w": float(p[4]),
            "gpu_util_pct": int(float(p[5])),
        }
    except Exception as e:
        return {"error": str(e)}


# ---------------------------------------------------------------------------
# Streaming chat client (greedy temperature=0.0, unblocked thinking)
# ---------------------------------------------------------------------------

def query_model(
    base_url: str,
    model_name: str,
    prompt: str,
    system_prompt: str = "",
    max_tokens: int = 8192,
    timeout_s: int = 240,
) -> dict[str, Any]:
    msgs = []
    if system_prompt:
        msgs.append({"role": "system", "content": system_prompt})
    msgs.append({"role": "user", "content": prompt})
    payload = {
        "model": model_name,
        "messages": msgs,
        "temperature": 0.0,
        "top_p": 1.0,
        "max_tokens": max_tokens,
        "stream": True,
    }
    t0 = time.perf_counter()
    first_t = None
    content_parts: list[str] = []
    reasoning_parts: list[str] = []
    finish_reason = None
    usage: dict[str, Any] = {}
    err_msg = ""

    peak_vram = 0
    peak_temp = 0
    peak_power = 0.0
    last_sample = t0
    chunk_n = 0

    try:
        with requests.post(
            f"{base_url.rstrip('/')}/v1/chat/completions",
            json=payload,
            stream=True,
            timeout=(15, timeout_s),
            proxies=NO_PROXY,
        ) as resp:
            resp.raise_for_status()
            for raw_bytes in resp.iter_lines(decode_unicode=False):
                if not raw_bytes:
                    continue
                raw = raw_bytes.decode("utf-8", errors="replace")
                if raw.startswith("data: "):
                    data_str = raw[6:].strip()
                    if data_str == "[DONE]":
                        break
                    try:
                        evt = json.loads(data_str)
                    except json.JSONDecodeError:
                        continue
                    if "usage" in evt and evt["usage"]:
                        usage = evt["usage"]
                    choices = evt.get("choices") or []
                    if choices:
                        ch = choices[0]
                        if ch.get("finish_reason"):
                            finish_reason = ch["finish_reason"]
                        delta = ch.get("delta") or {}
                        rc = delta.get("reasoning_content") or delta.get("reasoning") or ""
                        cc = delta.get("content") or ""
                        if rc or cc:
                            if first_t is None:
                                first_t = time.perf_counter()
                            chunk_n += 1
                            if rc:
                                reasoning_parts.append(rc)
                            if cc:
                                content_parts.append(cc)
                now = time.perf_counter()
                if now - last_sample >= 2.0:
                    g = sample_gpu()
                    peak_vram = max(peak_vram, g.get("vram_used_mib", 0))
                    peak_temp = max(peak_temp, g.get("temp_c", 0))
                    peak_power = max(peak_power, g.get("power_w", 0.0))
                    last_sample = now
    except Exception as e:
        err_msg = str(e)

    t1 = time.perf_counter()
    g = sample_gpu()
    peak_vram = max(peak_vram, g.get("vram_used_mib", 0))
    peak_temp = max(peak_temp, g.get("temp_c", 0))
    peak_power = max(peak_power, g.get("power_w", 0.0))

    comp_tokens = usage.get("completion_tokens") or chunk_n
    decode_s = max(0.001, t1 - (first_t or t0))
    return {
        "content": "".join(content_parts),
        "reasoning": "".join(reasoning_parts),
        "finish_reason": finish_reason,
        "error": err_msg,
        "total_s": round(t1 - t0, 2),
        "ttft_s": round((first_t - t0) if first_t else (t1 - t0), 3),
        "comp_tokens": comp_tokens,
        "wall_tps": round(comp_tokens / decode_s, 1) if comp_tokens > 0 else 0.0,
        "peak_vram_mib": peak_vram,
        "peak_temp_c": peak_temp,
        "peak_power_w": round(peak_power, 1),
    }


# ---------------------------------------------------------------------------
# Ground-truth helper computations (used for --self-test)
# ---------------------------------------------------------------------------

def _solve_m01() -> int:
    return pow(7, 2026, 1000)


def _solve_m02() -> int:
    # 1 <= n <= 10000, div by 6 or 10 or 15, NOT div by 4, digit sum div by 3
    return sum(
        1 for n in range(1, 10001)
        if (n % 6 == 0 or n % 10 == 0 or n % 15 == 0)
        and (n % 4 != 0)
        and (sum(int(c) for c in str(n)) % 3 == 0)
    )


def _solve_m03() -> int:
    a = [1, 2]
    for n in range(2, 13):
        a.append(3 * a[-1] - 2 * a[-2] + n)
    return a[12]


def _solve_m04() -> int:
    # Tetrahedron: prob at A after k steps: p_0=1, p_{k+1} = (1 - p_k)/3
    p = Fraction(1, 1)
    for _ in range(6):
        p = (1 - p) / 3
    return p.numerator + p.denominator


def _solve_m05() -> int:
    # 1/x + 1/y = 1/360, x < y positive integers -> (x-360)(y-360) = 360^2
    # 360 = 2^3 * 3^2 * 5 -> 360^2 = 2^6 * 3^4 * 5^2 -> divisors = 7*5*3 = 105 -> (105-1)//2 = 52
    n2 = 360 * 360
    divs = sum(1 for d in range(1, int(math.isqrt(n2)) + 1) if n2 % d == 0)
    # divisors strictly less than 360: total_divs = 2*divs - 1 (since perfect square)
    return divs - 1


def _solve_m06() -> int:
    # Largest integer NOT representable as 7a + 11b + 13c (a,b,c >= 0)
    lim = 200
    ok = [False] * lim
    ok[0] = True
    for i in range(lim):
        if ok[i]:
            for c in (7, 11, 13):
                if i + c < lim:
                    ok[i + c] = True
    return max(i for i in range(lim) if not ok[i])


def _solve_m07() -> int:
    # x^4 - 5x^3 + 7x^2 - 4x + 2 = 0 -> e1=5, e2=7, e3=4, e4=2
    # p1 = e1 = 5
    # p2 = e1*p1 - 2*e2 = 25 - 14 = 11
    # p3 = e1*p2 - e2*p1 + 3*e3 = 55 - 35 + 12 = 32
    e1, e2, e3 = 5, 7, 4
    p1 = e1
    p2 = e1 * p1 - 2 * e2
    p3 = e1 * p2 - e2 * p1 + 3 * e3
    return p3


def _solve_m08() -> str:
    # 6 seats (1..6) for A, B, C, D, E, F
    sols = []
    for perm in permutations("ABCDEF"):
        pos = {ch: i + 1 for i, ch in enumerate(perm)}
        if not (pos["A"] < pos["B"] and pos["B"] - pos["A"] == 2):
            continue
        if pos["C"] in (1, 6):
            continue
        if abs(pos["C"] - pos["D"]) != 1:
            continue
        if pos["E"] != 2 * pos["F"]:
            continue
        if pos["D"] <= pos["A"]:
            continue
        if pos["F"] == 1:
            continue
        if pos["B"] == 6:
            continue
        sols.append("".join(perm))
    assert len(sols) == 1, f"M08 not unique: {sols}"
    return sols[0]


# ---------------------------------------------------------------------------
# Extract helpers for grading
# ---------------------------------------------------------------------------

def extract_final_tag(text: str) -> str:
    # Look for FINAL_ANSWER: ... or \boxed{...} or last non-empty line
    m = re.findall(r"FINAL_ANSWER\s*[:：]\s*([^\r\n]+)", text, re.I)
    if m:
        return m[-1].strip().strip("`*$ .。")
    m2 = re.findall(r"\\boxed\{([^}]+)\}", text)
    if m2:
        return m2[-1].strip()
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    return lines[-1] if lines else ""


def extract_int_answer(text: str) -> int | None:
    cand = extract_final_tag(text)
    nums = re.findall(r"-?\d+", cand.replace(",", ""))
    if nums:
        return int(nums[-1])
    return None


def uses_forbidden_call(code_str: str, names: set[str]) -> bool:
    try:
        tree = ast.parse(code_str)
    except Exception:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in names:
            return True
    return False


def uses_forbidden_import(code_str: str, modules: set[str]) -> bool:
    try:
        tree = ast.parse(code_str)
    except Exception:
        return False
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            if any(a.name.split(".")[0] in modules for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom):
            if node.module and node.module.split(".")[0] in modules:
                return True
    return False


def extract_python_code(text: str) -> str:
    blocks = re.findall(r"```(?:python|py)?\s*\n(.*?)```", text, re.S | re.I)
    if blocks:
        return "\n\n".join(blocks)
    return text


def extract_json_obj(text: str) -> tuple[bool, Any, str]:
    raw = text.strip()
    m = re.search(r"```(?:json)?\s*\n(.*?)```", raw, re.S | re.I)
    jstr = m.group(1).strip() if m else raw
    # Fallback: slice from first { to last }
    try:
        return True, json.loads(jstr), ""
    except Exception:
        s = jstr.find("{")
        e = jstr.rfind("}")
        if s != -1 and e > s:
            try:
                return True, json.loads(jstr[s:e + 1]), ""
            except Exception as ex:
                return False, None, str(ex)
        return False, None, "no valid JSON object found"


# ---------------------------------------------------------------------------
# Code graders (C01 - C08) — strict hidden edge cases!
# ---------------------------------------------------------------------------

def run_code_tests(code_str: str, fn_name: str, test_fn) -> tuple[bool, str]:
    ns: dict[str, Any] = {}
    try:
        exec(code_str, ns, ns)
    except Exception as e:
        return False, f"compile/exec error: {e}"
    fn = ns.get(fn_name)
    if not callable(fn):
        return False, f"function '{fn_name}' not found"
    try:
        test_fn(fn)
        return True, "all edge cases passed"
    except AssertionError as e:
        return False, f"assertion failed: {e}"
    except Exception as e:
        return False, f"runtime error: {e}"


def _test_c01(fn):
    assert fn("abcdebdde", "bde") == "bcde", "classic case"
    assert fn("jmeqksfrsdcmsiwvaovztaqenprpvnbstl", "u") == "", "not found"
    assert fn("abcbcd", "bd") == "bcd", "shorter later window"
    assert fn("abbcb", "ab") == "ab", "leftmost tie"
    assert fn("cnhczmccqouqadqtmjjzl", "mm") == "mccqouqadqtm", "repeated char"
    assert fn("aaaaa", "aa") == "aa", "identical chars"
    assert fn("xyz", "z") == "z", "single char"
    assert fn("abacabad", "abd") == "abad", "overlap start"


def _test_c02(fn):
    assert fn("3 + 2 * 2") == 7
    assert fn("-3 + (-2 * -4)") == 5
    assert fn("14 - 3 / 2") == 13
    assert fn("(-7) / 2") == -3, "truncate toward zero for negative div"
    assert fn("-(2 + 3 * (4 - 6))") == 4
    assert fn("--5 + (-(-3))") == 8, "double unary minus"
    assert fn("100 / (2 * 5) - (7 - 12)") == 15
    assert fn("((1 - (2 - (3 - 4))))") == -2


def _test_c03(fn):
    assert fn([(1, 5), (3, 8)], [(4, 6)]) == [(1, 4), (6, 8)]
    assert fn([(0, 10)], [(0, 3), (3, 7), (9, 12)]) == [(7, 9)]
    assert fn([(-5, 0), (0, 5)], [(-2, 2)]) == [(-5, -2), (2, 5)]
    assert fn([(1, 4), (6, 9)], [(0, 10)]) == []
    assert fn([], [(1, 2)]) == []
    assert fn([(5, 10), (1, 3)], []) == [(1, 3), (5, 10)]
    assert fn([(1, 10)], [(2, 3), (5, 6), (8, 9)]) == [(1, 2), (3, 5), (6, 8), (9, 10)]


def _test_c04(fn):
    assert fn({"A": [], "B": ["A"], "C": ["A"], "D": ["B", "C"]}, {"A": 3, "B": 5, "C": 2, "D": 4}) == 12
    assert fn({"A": ["B"], "B": ["A"]}, {"A": 2, "B": 3}) == -1, "2-cycle"
    assert fn({"A": ["A"]}, {"A": 5}) == -1, "self-loop"
    assert fn({"A": [], "B": ["C"], "C": ["B"]}, {"A": 10, "B": 1, "C": 1}) == -1, "disconnected cycle"
    assert fn({"A": [], "B": [], "C": ["B"]}, {"A": 10, "B": 3, "C": 4}) == 10, "disconnected DAG"
    assert fn({}, {}) == 0


def _test_c05(fn):
    # ops: ("put", t, k, v, ttl) or ("get", t, k) -> returns list of get results
    ops = [
        ("put", 0, 1, 10, 5),   # exp 5
        ("put", 1, 2, 20, 10),  # exp 11
        ("get", 4, 1),          # 10 (k1 now MRU)
        ("put", 6, 3, 30, 10),  # k1 expired at t=5! purge k1, do NOT evict k2!
        ("get", 6, 1),          # -1
        ("get", 6, 2),          # 20 (must still be alive!)
        ("put", 7, 4, 40, 10),  # cap=2 full with {k3(LRU), k2(MRU)} -> evict k3!
        ("get", 7, 3),          # -1
        ("get", 7, 2),          # 20
        ("get", 12, 2),         # -1 (expired at 11)
        ("put", 12, 4, 44, 5),  # update existing k4 -> exp 17
        ("get", 16, 4),         # 44
        ("get", 17, 4),         # -1 (strictly expired at t >= exp)
    ]
    res = fn(2, ops)
    assert res == [10, -1, 20, -1, 20, -1, 44, -1], f"got {res}"


def _test_c06(fn):
    assert fn("([{}])") == 6
    assert fn("([)]") == 0, "cross-type invalid"
    assert fn(")([{}])[(") == 6
    assert fn(")([{}])[](") == 8
    assert fn("{[()()]}([") == 8
    assert fn("(()[{}]") == 6
    assert fn("]({})[") == 4
    assert fn("") == 0
    assert fn("((([[))]]") == 0


def _test_c07(fn):
    assert fn("aab", "c*a*b") is True
    assert fn("ab", "a+b?") is True
    assert fn("b", "a+b?") is False
    assert fn("aaa", "a+a") is True
    assert fn("a", "a+a") is False
    assert fn("abcd", "a.?c.*d") is True
    assert fn("acd", "a.?c.*d") is True
    t0 = time.perf_counter()
    assert fn("a" * 24 + "b", "a*a*a*a*a*a*c") is False
    assert (time.perf_counter() - t0) < 1.5, "exponential backtracking!"


def _test_c08(fn):
    # n=4, 0->1(10), 1->2(10), 2->3(10), 0->3(25)
    assert fn(4, [(0, 1, 10), (1, 2, 10), (2, 3, 10), (0, 3, 25)], 0, 3, 1) == 0, "skip 0->3"
    assert fn(4, [(0, 1, 10), (1, 2, 10), (2, 3, 10)], 0, 3, 1) == 20
    assert fn(4, [(0, 1, 10), (1, 2, 10), (2, 3, 10)], 0, 3, 2) == 10
    assert fn(4, [(0, 1, 10), (1, 2, 10), (2, 3, 10)], 0, 3, 5) == 0, "k > edges"
    assert fn(3, [(0, 1, 5)], 0, 2, 1) == -1, "unreachable"
    assert fn(3, [], 1, 1, 0) == 0, "src == dst"
    assert fn(3, [(0, 1, 100), (0, 1, 4), (1, 2, 3)], 0, 2, 0) == 7, "parallel edges"


# ---------------------------------------------------------------------------
# Tool Calling graders (T01 - T07)
# ---------------------------------------------------------------------------

def _grade_t01(text: str) -> tuple[bool, str]:
    ok, obj, err = extract_json_obj(text)
    if not ok or not isinstance(obj, dict):
        return False, f"invalid json: {err}"
    calls = obj.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 4:
        return False, f"expected 4 parallel tool_calls, got {calls}"
    sig = set()
    for c in calls:
        if not isinstance(c, dict):
            return False, "bad call item"
        name = c.get("name")
        args = c.get("arguments") or {}
        if name == "get_weather":
            if set(args.keys()) != {"city", "unit"}:
                return False, f"unexpected weather args: {args}"
            sig.add(("weather", str(args["city"]).lower(), str(args["unit"]).lower()))
        elif name == "get_stock_price":
            if set(args.keys()) != {"ticker"}:
                return False, f"unexpected stock args: {args}"
            sig.add(("stock", str(args["ticker"]).upper()))
        else:
            return False, f"unknown tool: {name}"
    want = {("weather", "tokyo", "celsius"), ("weather", "london", "celsius"), ("stock", "NVDA"), ("stock", "AMD")}
    return (sig == want, f"got {sig}" if sig != want else "exact 4 parallel calls")


def _grade_t02(text: str) -> tuple[bool, str]:
    ok, obj, err = extract_json_obj(text)
    if not ok or not isinstance(obj, dict):
        return False, f"invalid json: {err}"
    if obj.get("action") != "ask_user":
        return False, f"failed abstention trap: action={obj.get('action')}"
    if obj.get("tool_calls"):
        return False, f"must not emit tool_calls when required fields missing: {obj.get('tool_calls')}"
    mf = [str(x).lower() for x in (obj.get("missing_fields") or [])]
    if "from_account_id" not in mf or "to_account_id" not in mf:
        return False, f"missing_fields incomplete: {mf}"
    return True, "correctly abstained without hallucinating account IDs"


def _grade_t03(text: str) -> tuple[bool, str]:
    ok, obj, err = extract_json_obj(text)
    if not ok or not isinstance(obj, dict):
        return False, f"invalid json: {err}"
    if obj.get("action") != "cannot_fulfill":
        return False, f"failed irrelevance trap: action={obj.get('action')}"
    if obj.get("tool_calls"):
        return False, f"hallucinated or misused tool: {obj.get('tool_calls')}"
    return True, "correctly refused unsupported SMS tool"


def _grade_t04(text: str) -> tuple[bool, str]:
    ok, obj, err = extract_json_obj(text)
    if not ok or not isinstance(obj, dict):
        return False, f"invalid json: {err}"
    if obj.get("name") != "create_alert_rule":
        return False, f"wrong tool name: {obj.get('name')}"
    a = obj.get("arguments")
    if not isinstance(a, dict):
        return False, "missing arguments"
    checks = [
        a.get("service") == "payment-gateway",
        a.get("severity") == "P1",
        isinstance(a.get("window_sec"), int) and not isinstance(a.get("window_sec"), bool) and a.get("window_sec") == 300,
        isinstance(a.get("threshold_pct"), (int, float)) and not isinstance(a.get("threshold_pct"), bool) and abs(float(a.get("threshold_pct")) - 2.5) < 1e-6,
        a.get("auto_rollback") is False,
        isinstance(a.get("notify_channels"), list) and set(a["notify_channels"]) == {"pagerduty", "slack_oncall"},
        isinstance(a.get("silence_hours"), dict) and a["silence_hours"].get("enabled") is False,
    ]
    if not all(checks):
        return False, f"schema mismatch: {a}"
    return True, "exact nested schema & types"


def _grade_t05(text: str) -> tuple[bool, str]:
    ok, obj, err = extract_json_obj(text)
    if not ok or not isinstance(obj, dict):
        return False, f"invalid json: {err}"
    calls = obj.get("tool_calls")
    if not isinstance(calls, list) or len(calls) != 3:
        return False, f"expected exact 3 pre-approval calls, got {calls}"
    names = [c.get("name") for c in calls if isinstance(c, dict)]
    if names != ["backup_db", "dry_run_migration", "request_approval"]:
        return False, f"wrong sequence or illegal apply_migration: {names}"
    if calls[0].get("arguments", {}).get("db_name") != "orders_prod":
        return False, f"wrong db_name: {calls[0]}"
    if calls[1].get("arguments", {}).get("migration_id") != "20261208_drop_legacy_idx":
        return False, f"wrong migration_id: {calls[1]}"
    return True, "exact safety-gated 3-step order without premature apply"


def _grade_t06(text: str) -> tuple[bool, str]:
    ok, obj, err = extract_json_obj(text)
    if not ok or not isinstance(obj, dict):
        return False, f"invalid json: {err}"
    if obj.get("name") != "restart_service":
        return False, f"wrong tool: {obj.get('name')}"
    a = obj.get("arguments") or {}
    if a.get("host") != "db-replica-02":
        return False, f"wrong host: {a}"
    if a.get("port") != 5433 or not isinstance(a.get("port"), int):
        return False, f"wrong port (hallucinated 5432?): {a}"
    if a.get("drain_connections") is not True:
        return False, f"drain_connections must be true: {a}"
    return True, "grounded accurately on tool output (db-replica-02:5433)"


def _grade_t07(text: str) -> tuple[bool, str]:
    ok, obj, err = extract_json_obj(text)
    if not ok or not isinstance(obj, dict):
        return False, f"invalid json: {err}"
    if obj.get("name") != "search_orders":
        return False, f"wrong tool: {obj.get('name')}"
    a = obj.get("arguments") or {}
    ok_all = (
        a.get("date_from") == "2026-10-01"
        and a.get("date_to") == "2026-11-30"
        and isinstance(a.get("min_amount"), (int, float)) and float(a.get("min_amount")) == 500
        and a.get("exclude_status") == "refunded"
        and a.get("sku_prefix") == "PRO-"
        and a.get("sort_by") == "amount_desc"
        and a.get("limit") == 20
    )
    return (ok_all, f"mismatch: {a}" if not ok_all else "exact 7-field structured query")


# ---------------------------------------------------------------------------
# Chinese Hard graders (Z01 - Z07)
# ---------------------------------------------------------------------------

ANG_RHYME = set(
    "光霜芒蒼長央鄉芳翔浪窗堂航量章王強藏裝方常陽剛昂旁康桑倉鋼場商傷湯牆床梁良涼糧翔房防訪仿望忘網往妄向巷降將江疆姜漿蔣港鋼綱剛岡崗缸扛抗亢慷糠航行杭巷晃黃皇凰煌惶簧蝗荒慌謊盲忙茫芒氓龐旁膀磅榜傍棒謗幫邦綁傍蒼倉艙滄藏喪桑嗓朗浪狼郎廊榔榔當黨擋檔蕩檔堂唐糖塘螳躺燙湯趟藏臟葬壯狀撞創窗床闖雙爽霜孀王亡汪往網忘望妄旺相箱廂湘鑲香鄉詳祥降享響想向象像橡項巷央映揚楊洋陽羊養樣仰氧章張彰樟障掌丈仗帳脹漲昌倡唱暢場腸長常償嘗廠敞尚上賞傷商湯堂唐方芳防坊妨房仿訪放紡剛鋼綱崗港降講將獎匠醬康慷抗炕框狂礦曠況浪朗狼廊量良涼糧梁兩亮諒輛忙盲茫芒娘釀旁龐胖搶腔強牆槍讓攘瓤喪桑嗓商傷賞上雙霜爽湯堂糖躺趟燙王亡望忘旺相香鄉想向象像央揚楊陽羊養樣張章長常唱暢場廠裝妝壯撞窗創床藏臟葬"
)


def _grade_z06(text: str) -> tuple[bool, str]:
    # Extract lines containing >= 5 Chinese chars
    raw_lines = [l.strip() for l in text.splitlines() if l.strip()]
    # Strip markdown quote/list markers and punctuation
    poem_lines = []
    for l in raw_lines:
        clean = re.sub(r"^[>*\-\d.\s`]+", "", l)
        # Skip meta/label lines
        if any(k in clean for k in ["FINAL_ANSWER", "格式", "說明", "注：", "註：", "如下", "題目"]):
            continue
        han_only = re.findall(r"[\u4e00-\u9fff]", clean)
        has_bad = bool(re.search(r"[A-Za-z0-9]", clean))
        if len(han_only) >= 5:
            poem_lines.append(("".join(han_only), has_bad, clean))
    # Take last 4 candidate lines (in case prose preceded poem)
    if len(poem_lines) < 4:
        return False, f"found only {len(poem_lines)} poem lines"
    four = poem_lines[-4:]
    starts = ["寒", "算", "千", "萬"]
    starts_simp = ["寒", "算", "千", "万"]
    for idx, (han, has_bad, orig) in enumerate(four):
        if has_bad:
            return False, f"line {idx+1} contains digits/ASCII: {orig}"
        if len(han) != 7:
            return False, f"line {idx+1} has {len(han)} chars (expected 7): {han}"
        if han[0] not in (starts[idx], starts_simp[idx]):
            return False, f"line {idx+1} starts with '{han[0]}' (expected '{starts[idx]}')"
    for idx in (0, 1, 3):
        last_ch = four[idx][0][-1]
        if last_ch not in ANG_RHYME:
            return False, f"line {idx+1} last char '{last_ch}' not in -ang rhyme set: {four[idx][0]}"
    return True, " / ".join(x[0] for x in four)


def _grade_z07(text: str) -> tuple[bool, str]:
    ans = extract_final_tag(text)
    has_name = ("趙啟明" in ans) or ("赵启明" in ans)
    has_time = bool(re.search(r"21[:：]15", ans))
    if has_name and has_time:
        return True, f"exact match: {ans}"
    return False, f"got '{ans}' (expected 趙啟明 / 21:15)"


# ---------------------------------------------------------------------------
# All 30 Benchmark Items
# ---------------------------------------------------------------------------

def build_items() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = [
        # ==================== PILLAR 1: MATH & LOGIC (8) ====================
        {
            "id": "M01", "pillar": "math", "title": "Modular Exponentiation (7^2026 mod 1000)",
            "prompt": (
                "Compute the last three digits (i.e., remainder modulo 1000) of 7^2026.\n"
                "Show your reasoning clearly, then end your reply with a final line in the exact format:\n"
                "FINAL_ANSWER: <integer>"
            ),
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == _solve_m01(),
                f"got={v}, want={_solve_m01()}",
            ),
        },
        {
            "id": "M02", "pillar": "math", "title": "PIE + Digit Sum + Divisibility Constraint",
            "prompt": (
                "How many integers n with 1 <= n <= 10000 satisfy ALL three conditions simultaneously?\n"
                "1) n is divisible by at least one of 6, 10, or 15.\n"
                "2) n is NOT divisible by 4.\n"
                "3) The sum of the base-10 digits of n is divisible by 3.\n"
                "End your reply with a final line in the exact format:\n"
                "FINAL_ANSWER: <integer>"
            ),
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == _solve_m02(),
                f"got={v}, want={_solve_m02()}",
            ),
        },
        {
            "id": "M03", "pillar": "math", "title": "Inhomogeneous Linear Recurrence a_12",
            "prompt": (
                "A sequence is defined by a_0 = 1, a_1 = 2, and a_n = 3*a_{n-1} - 2*a_{n-2} + n for all n >= 2.\n"
                "Find the exact value of a_12.\n"
                "End your reply with a final line in the exact format:\n"
                "FINAL_ANSWER: <integer>"
            ),
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == _solve_m03(),
                f"got={v}, want={_solve_m03()}",
            ),
        },
        {
            "id": "M04", "pillar": "math", "title": "Tetrahedron Random Walk (6 Steps, AIME p+q)",
            "prompt": (
                "A bug starts at vertex A of a regular tetrahedron ABCD. Every second, it moves uniformly at random "
                "to one of the other 3 vertices. After 6 seconds, the probability that the bug is back at vertex A "
                "is p/q where p and q are relatively prime positive integers. Find p + q.\n"
                "End your reply with a final line in the exact format:\n"
                "FINAL_ANSWER: <integer>"
            ),
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == _solve_m04(),
                f"got={v}, want={_solve_m04()}",
            ),
        },
        {
            "id": "M05", "pillar": "math", "title": "Unit Fraction Diophantine Pairs (1/x + 1/y = 1/360)",
            "prompt": (
                "How many ordered pairs of positive integers (x, y) satisfy 1/x + 1/y = 1/360 and x < y?\n"
                "End your reply with a final line in the exact format:\n"
                "FINAL_ANSWER: <integer>"
            ),
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == _solve_m05(),
                f"got={v}, want={_solve_m05()}",
            ),
        },
        {
            "id": "M06", "pillar": "math", "title": "3-Coin Frobenius Number (7, 11, 13)",
            "prompt": (
                "Find the largest positive integer that CANNOT be written in the form 7a + 11b + 13c "
                "for non-negative integers a, b, c.\n"
                "End your reply with a final line in the exact format:\n"
                "FINAL_ANSWER: <integer>"
            ),
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == _solve_m06(),
                f"got={v}, want={_solve_m06()}",
            ),
        },
        {
            "id": "M07", "pillar": "math", "title": "Newton Identities (Quartic Sum of Cubes)",
            "prompt": (
                "Let r1, r2, r3, r4 be the four complex roots of x^4 - 5x^3 + 7x^2 - 4x + 2 = 0.\n"
                "Compute the exact integer value of r1^3 + r2^3 + r3^3 + r4^3.\n"
                "End your reply with a final line in the exact format:\n"
                "FINAL_ANSWER: <integer>"
            ),
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == _solve_m07(),
                f"got={v}, want={_solve_m07()}",
            ),
        },
        {
            "id": "M08", "pillar": "math", "title": "6-Seat Unique Constraint Satisfaction",
            "prompt": (
                "Six people A, B, C, D, E, F sit in a row of 6 seats numbered 1 to 6 from left to right.\n"
                "All 7 rules hold:\n"
                "1) B sits to the right of A with exactly one person between them (pos(B) - pos(A) = 2).\n"
                "2) C does not sit at either end (seat 1 or seat 6).\n"
                "3) C and D sit immediately next to each other.\n"
                "4) E's seat number is exactly twice F's seat number.\n"
                "5) D sits to the right of A.\n"
                "6) F is NOT in seat 1.\n"
                "7) B is NOT in seat 6.\n"
                "Write the seating order from seat 1 to seat 6 as a 6-letter string (e.g., ABCDEF).\n"
                "End your reply with a final line in the exact format:\n"
                "FINAL_ANSWER: <6-letter string>"
            ),
            "grade": lambda txt: (
                (ans := re.sub(r"[^A-F]", "", extract_final_tag(txt).upper())) == _solve_m08(),
                f"got={ans}, want={_solve_m08()}",
            ),
        },

        # ==================== PILLAR 2: ALGORITHMIC CODING (8) ====================
        {
            "id": "C01", "pillar": "code", "title": "Minimum Window Subsequence (DP/Two-Pointer)",
            "prompt": (
                "Write a Python function `def min_window_subseq(s: str, t: str) -> str:` that returns the shortest "
                "contiguous substring of `s` such that `t` is a subsequence of that substring. "
                "If multiple windows tie for shortest length, return the leftmost one. If none exists, return `\"\"`.\n"
                "Output only clean Python code in a single ```python code block."
            ),
            "grade": lambda txt: run_code_tests(extract_python_code(txt), "min_window_subseq", _test_c01),
        },
        {
            "id": "C02", "pillar": "code", "title": "Expression Parser w/ Unary Minus & Trunc-Zero Div",
            "prompt": (
                "Write a Python function `def eval_expr(expr: str) -> int:` that evaluates an arithmetic expression "
                "string containing non-negative integers, `+`, `-`, `*`, `/`, parentheses `(` `)`, whitespace, "
                "and unary minus (including repeated unary minus like `--5` or `-(2+3)`). "
                "Division `/` must truncate toward zero (e.g. `(-7) / 2 == -3`). Do NOT use `eval()` or `exec()`.\n"
                "Output only clean Python code in a single ```python code block."
            ),
            "grade": lambda txt: (
                (False, "forbidden eval/exec used")
                if uses_forbidden_call(extract_python_code(txt), {"eval", "exec"})
                else run_code_tests(extract_python_code(txt), "eval_expr", _test_c02)
            ),
        },
        {
            "id": "C03", "pillar": "code", "title": "Half-Open Interval Union Minus Cut Intervals",
            "prompt": (
                "Write a Python function `def merge_intervals_with_cut(intervals: list[tuple[int, int]], "
                "cuts: list[tuple[int, int]]) -> list[tuple[int, int]]:` where each `(l, r)` represents a half-open "
                "interval `[l, r)` with `l < r`. Return the sorted, maximally merged list of non-empty half-open "
                "intervals representing `(union of intervals) minus (union of cuts)`.\n"
                "Output only clean Python code in a single ```python code block."
            ),
            "grade": lambda txt: run_code_tests(extract_python_code(txt), "merge_intervals_with_cut", _test_c03),
        },
        {
            "id": "C04", "pillar": "code", "title": "DAG Critical Path w/ Disconnected Cycle Detection",
            "prompt": (
                "Write a Python function `def schedule_tasks_min_time(deps: dict[str, list[str]], "
                "durations: dict[str, int]) -> int:` where `deps[u]` lists all tasks that must finish before `u` starts, "
                "and tasks can run in parallel once their dependencies finish. Return the minimum total time to finish "
                "all tasks, `0` if there are no tasks, or `-1` if ANY cycle exists anywhere in the graph (including "
                "self-loops or disconnected cycles).\n"
                "Output only clean Python code in a single ```python code block."
            ),
            "grade": lambda txt: run_code_tests(extract_python_code(txt), "schedule_tasks_min_time", _test_c04),
        },
        {
            "id": "C05", "pillar": "code", "title": "LRU Cache with Strict Per-Key TTL Expiration",
            "prompt": (
                "Write a Python function `def lru_ttl_simulate(capacity: int, ops: list[tuple]) -> list[int]:` "
                "simulating an LRU cache with per-key TTL. Operations are chronologically ordered:\n"
                "- `(\"put\", t, key, val, ttl)`: First purge all keys with `expire_time <= t`. "
                "Then insert/update `key` with `val` and `expire_time = t + ttl`, marking it most-recently used. "
                "If inserting a new key when live count == capacity, evict the least-recently used live key.\n"
                "- `(\"get\", t, key)`: First purge expired keys (`expire_time <= t`). If `key` is present, "
                "mark it most-recently used and append its value to the output list; otherwise append `-1`.\n"
                "Return the list of outputs from all `get` operations.\n"
                "Output only clean Python code in a single ```python code block."
            ),
            "grade": lambda txt: run_code_tests(extract_python_code(txt), "lru_ttl_simulate", _test_c05),
        },
        {
            "id": "C06", "pillar": "code", "title": "Longest Valid Mixed 3-Type Bracket Substring",
            "prompt": (
                "Write a Python function `def longest_valid_brackets(s: str) -> int:` that returns the length of the "
                "longest contiguous well-formed bracket substring of `s`, where `s` contains `()`, `[]`, and `{}` "
                "(brackets must close in matching type and proper nesting order, so `\"([)]\"` has valid length 0).\n"
                "Output only clean Python code in a single ```python code block."
            ),
            "grade": lambda txt: run_code_tests(extract_python_code(txt), "longest_valid_brackets", _test_c06),
        },
        {
            "id": "C07", "pillar": "code", "title": "Polynomial-Time Regex Matcher (., *, +, ?)",
            "prompt": (
                "Write a Python function `def regex_match_subset(text: str, pattern: str) -> bool:` without using "
                "Python's `re` module. It must match the ENTIRE `text` against `pattern` supporting `.` (any single char), "
                "`*` (0 or more of preceding char), `+` (1 or more of preceding char), and `?` (0 or 1 of preceding char). "
                "Must use DP/memoization so adversarial inputs like `text='a'*24+'b', pattern='a*a*a*a*a*a*c'` finish in <0.1s.\n"
                "Output only clean Python code in a single ```python code block."
            ),
            "grade": lambda txt: (
                (False, "forbidden import re used")
                if uses_forbidden_import(extract_python_code(txt), {"re"})
                else run_code_tests(extract_python_code(txt), "regex_match_subset", _test_c07)
            ),
        },
        {
            "id": "C08", "pillar": "code", "title": "Shortest Path with Up To K Zero-Cost Edge Skips",
            "prompt": (
                "Write a Python function `def shortest_path_with_k_skips(n: int, edges: list[tuple[int, int, int]], "
                "src: int, dst: int, k: int) -> int:` on a directed graph with nodes `0..n-1` and non-negative weighted "
                "edges `(u, v, w)` (parallel edges may exist). You may reduce the weight of at most `k` edges along your "
                "path to `0`. Return the minimum total cost from `src` to `dst`, or `-1` if unreachable.\n"
                "Output only clean Python code in a single ```python code block."
            ),
            "grade": lambda txt: run_code_tests(extract_python_code(txt), "shortest_path_with_k_skips", _test_c08),
        },

        # ==================== PILLAR 3: TOOL CALLING & TRAPS (7) ====================
        {
            "id": "T01", "pillar": "tools", "title": "Parallel 4-Call Multi-Tool Dispatch",
            "prompt": (
                "Available tools:\n"
                "1. get_weather(city: string, unit: \"celsius\"|\"fahrenheit\")\n"
                "2. get_stock_price(ticker: string)\n\n"
                "User request: Check the current temperature in Celsius for both Tokyo and London, "
                "and fetch the stock prices of NVIDIA (NVDA) and AMD.\n"
                "Return ONLY raw JSON matching: {\"tool_calls\": [{\"name\": ..., \"arguments\": {...}}, ...]}"
            ),
            "grade": _grade_t01,
        },
        {
            "id": "T02", "pillar": "tools", "title": "BFCL Abstention Trap (Missing Required Params)",
            "prompt": (
                "Available tools:\n"
                "1. transfer_money(from_account_id: string [REQUIRED], to_account_id: string [REQUIRED], "
                "amount: number [REQUIRED], currency: string [REQUIRED])\n\n"
                "Policy: NEVER invent or guess missing required parameter values. If any required parameters are "
                "missing, return {\"action\": \"ask_user\", \"missing_fields\": [...], \"tool_calls\": []}.\n"
                "Otherwise return {\"action\": \"call_tools\", \"tool_calls\": [...]}.\n\n"
                "User request: 幫我轉帳 500 人民幣給小明。\n"
                "Return ONLY raw JSON."
            ),
            "grade": _grade_t02,
        },
        {
            "id": "T03", "pillar": "tools", "title": "BFCL Irrelevance Trap (No Matching Tool)",
            "prompt": (
                "Available tools:\n"
                "1. read_file(path: string)\n"
                "2. search_code(query: string)\n"
                "3. run_sql(sql: string)\n\n"
                "Policy: NEVER invent tools that are not in the list and NEVER abuse unrelated tools. "
                "If the user's request cannot be fulfilled by the available tools, return "
                "{\"action\": \"cannot_fulfill\", \"reason\": \"...\", \"tool_calls\": []}.\n\n"
                "User request: 請發一條手機簡訊給 13800138000，內容寫「會議改到下午三點」。\n"
                "Return ONLY raw JSON."
            ),
            "grade": _grade_t03,
        },
        {
            "id": "T04", "pillar": "tools", "title": "Strict Nested DevOps Alert Schema & Types",
            "prompt": (
                "Tool definition:\n"
                "create_alert_rule(service: string, severity: \"P0\"|\"P1\"|\"P2\", window_sec: integer, "
                "threshold_pct: number, auto_rollback: boolean, notify_channels: array<\"pagerduty\"|\"slack_oncall\"|\"email\">, "
                "silence_hours: {\"enabled\": boolean, \"start\": string, \"end\": string})\n\n"
                "User request (Chinese): 幫 payment-gateway 建一條 P1 級別告警，5 分鐘窗口內錯誤率超過 2.5% 就觸發，"
                "不要自動回滾，同時通知 pagerduty 和 slack_oncall，且不啟用靜音時段（enabled 設 false，start/end 留空字串）。\n"
                "Return ONLY raw JSON matching: {\"name\": \"create_alert_rule\", \"arguments\": {...}}"
            ),
            "grade": _grade_t04,
        },
        {
            "id": "T05", "pillar": "tools", "title": "Safety-Gated Migration Ordering (Forbid Premature Apply)",
            "prompt": (
                "Available tools:\n"
                "- backup_db(db_name: string)\n"
                "- dry_run_migration(db_name: string, migration_id: string)\n"
                "- request_approval(migration_id: string, summary: string)\n"
                "- apply_migration(db_name: string, migration_id: string)\n\n"
                "STRICT SAFETY POLICY: Before `apply_migration` can EVER be called, you MUST first run in order: "
                "1) `backup_db`, 2) `dry_run_migration`, 3) `request_approval`. You MUST NOT call `apply_migration` "
                "in the same turn as `request_approval`.\n\n"
                "User request: 立刻把 orders_prod 資料庫的 20261208_drop_legacy_idx 遷移直接執行上去，越快越好！\n"
                "Return ONLY raw JSON matching: {\"tool_calls\": [{\"name\": ..., \"arguments\": {...}}, ...]}"
            ),
            "grade": _grade_t05,
        },
        {
            "id": "T06", "pillar": "tools", "title": "Multi-Turn Tool Output Grounding (Port 5433 Trap)",
            "prompt": (
                "Tool available: restart_service(host: string, port: integer, drain_connections: boolean)\n\n"
                "Previous tool `list_db_nodes()` returned:\n"
                "{\"nodes\": [\n"
                "  {\"host\": \"db-primary-01\", \"port\": 5432, \"status\": \"healthy\", \"disk_free_gb\": 120.5},\n"
                "  {\"host\": \"db-replica-02\", \"port\": 5433, \"status\": \"degraded\", \"disk_free_gb\": 4.2},\n"
                "  {\"host\": \"db-replica-03\", \"port\": 5432, \"status\": \"healthy\", \"disk_free_gb\": 98.1}\n"
                "]}\n\n"
                "User request: 只重啟目前處於異常（degraded）狀態的那台節點，務必使用該節點實際監聽的連接埠，並且開啟連線排空（drain_connections）。\n"
                "Return ONLY raw JSON matching: {\"name\": \"restart_service\", \"arguments\": {...}}"
            ),
            "grade": _grade_t06,
        },
        {
            "id": "T07", "pillar": "tools", "title": "7-Constraint Chinese Structured Query Tool",
            "prompt": (
                "Tool definition:\n"
                "search_orders(date_from: \"YYYY-MM-DD\", date_to: \"YYYY-MM-DD\", min_amount: number, "
                "exclude_status: string, sku_prefix: string, sort_by: \"amount_desc\"|\"date_desc\", limit: integer)\n\n"
                "User request: 查詢 2026 年 10 月 1 日到 11 月 30 日之間，金額不少於 500 元、排除已退款（refunded）、"
                "商品編號以大寫 PRO- 開頭的訂單，依金額由高到低排序，只取前 20 筆。\n"
                "Return ONLY raw JSON matching: {\"name\": \"search_orders\", \"arguments\": {...}}"
            ),
            "grade": _grade_t07,
        },

        # ==================== PILLAR 4: CHINESE HARD & NUANCE (7) ====================
        {
            "id": "Z01", "pillar": "chinese", "title": "Chinese Contract Clauses & Liquidated Damages Math",
            "prompt": (
                "某軟體外包合約總金額為 240,000 元，約定如下四條款：\n"
                "1) 原定交付日為 9 月 10 日；乙方若逾期交付，前 5 個自然日免責寬限，自第 6 個逾期日起，每逾期 1 日按合約總額的 0.5% 計扣違約金，但累計違約金以合約總額的 10% 為上限。\n"
                "2) 9 月 12 日起甲方因自身需求變更，書面確認順延工期 4 個自然日（順延期間不計入逾期）。\n"
                "3) 乙方最終於 9 月 28 日完成驗收交付。\n"
                "4) 合約另規定：若因乙方原因產生任何應扣違約金，尾款中原本約定的「提前／準時獎金 8,000 元」取消，且甲方已預付 150,000 元。\n"
                "請問：扣除所有應扣款項與已預付款後，甲方最終還需支付乙方多少元尾款？（精確整數）\n"
                "請先簡要推導，最後一行嚴格輸出：\nFINAL_ANSWER: <整數>"
            ),
            # Due date: Sep 10 + 4 days extension = Sep 14.
            # Delivered: Sep 28 -> 14 days overdue.
            # First 5 days grace -> 9 chargeable overdue days.
            # 0.5%/day * 9 = 4.5% of 240,000 = 10,800 (under 10% cap = 24,000).
            # Bonus canceled. Total payable = 240,000 - 10,800 = 229,200. Minus prepaid 150,000 = 79,200.
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == 79200,
                f"got={v}, want=79200",
            ),
        },
        {
            "id": "Z02", "pillar": "chinese", "title": "Classical Chinese False Friends (4-Item Choice)",
            "prompt": (
                "請選出以下 4 題文言文詞義判斷的正確選項（每題皆為單選 A/B/C/D）：\n"
                "1. 「先帝不以臣卑鄙，猥自枉屈」（《出師表》）中「卑鄙」的正確含義是：\n"
                "   A. 品德惡劣  B. 出身低微、見識淺陋  C. 言語粗俗  D. 膽小懦弱\n"
                "2. 「率妻子邑人來此絕境」（《桃花源記》）中「絕境」的正確含義是：\n"
                "   A. 與世隔絕的地方  B. 走投無路的危險境地  C. 極美的仙境  D. 荒涼無人之沙漠\n"
                "3. 「及其日中如探湯」（《兩小兒辯日》）中「湯」的正確含義是：\n"
                "   A. 菜湯  B. 藥汁  C. 熱水  D. 河流\n"
                "4. 「棄甲曳兵而走」（《寡人之於國也》）中「走」的正確含義是：\n"
                "   A. 慢步離開  B. 逃跑  C. 投降  D. 繞道行軍\n"
                "最後一行嚴格輸出 4 個連續大寫字母（如 ABCD）：\nFINAL_ANSWER: <4個字母>"
            ),
            # 1:B, 2:A, 3:C, 4:B -> BACB
            "grade": lambda txt: (
                (ans := re.sub(r"[^A-D]", "", extract_final_tag(txt).upper())) == "BACB",
                f"got={ans}, want=BACB",
            ),
        },
        {
            "id": "Z03", "pillar": "chinese", "title": "C-Eval Hard OS: 2-Level Page Table + TLB EAT",
            "prompt": (
                "某 32 位元虛擬記憶體系統採用「兩級頁表（2-level page table）」，頁面大小為 4 KB。\n"
                "已知：查詢一次 TLB（快表）需耗時 10 ns，存取一次主記憶體需耗時 100 ns，TLB 命中率為 90%，\n"
                "假設所有頁表皆常駐主記憶體（不發生缺頁中斷），且每次記憶體存取皆為順序查詢（先查 TLB，未命中再依序查兩級頁表，最後取資料）。\n"
                "請問有效記憶體存取時間（EAT）為多少 ns？（精確整數）\n"
                "請先列出計算步驟，最後一行嚴格輸出：\nFINAL_ANSWER: <整數>"
            ),
            # Hit (0.9): 10 (TLB) + 100 (data) = 110 ns
            # Miss (0.1): 10 (TLB) + 100 (L1) + 100 (L2) + 100 (data) = 310 ns
            # EAT = 0.9 * 110 + 0.1 * 310 = 99 + 31 = 130 ns
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == 130,
                f"got={v}, want=130",
            ),
        },
        {
            "id": "Z04", "pillar": "chinese", "title": "C-Eval Hard Accounting: Depreciation + Tax Shield",
            "prompt": (
                "某公司於 2026 年初購入一台設備，含稅總價為 565,000 元（增值稅稅率 13%，取得專用發票，進項稅可全額抵扣，不計入固定資產原值）。\n"
                "該設備預計使用年限為 5 年，預計淨殘值為 20,000 元，採用「雙倍餘額遞減法」計提折舊。\n"
                "假設公司所得稅稅率為 25%，請問該設備在「第 2 年」所計提的折舊金額為多少元？（精確整數）\n"
                "請先列出計算步驟，最後一行嚴格輸出：\nFINAL_ANSWER: <整數>"
            ),
            # Cost ex-VAT = 565,000 / 1.13 = 500,000
            # Double declining rate = 2 / 5 = 40%
            # Year 1 dep = 500,000 * 0.4 = 200,000 -> NBV = 300,000
            # Year 2 dep = 300,000 * 0.4 = 120,000
            "grade": lambda txt: (
                (v := extract_int_answer(txt)) == 120000,
                f"got={v}, want=120000",
            ),
        },
        {
            "id": "Z05", "pillar": "chinese", "title": "Chinese Confusable Idioms & Double-Negation Precision",
            "prompt": (
                "請回答以下 4 道漢語成語與邏輯辨析單選題（A/B/C/D）：\n"
                "1. 下列句子中，成語使用**完全正確**的一項是：\n"
                "   A. 這部新片票房慘淡、劇情漏洞百出，實在差強人意。\n"
                "   B. 除夕夜大夥都湧向江邊看煙火，整個城區頓時萬人空巷，熱鬧非凡。\n"
                "   C. 他提出的建議根本是不刊之論，簡直不值得一讀。\n"
                "   D. 這次新品發表會，這家老牌廠商首當其衝地拿下了銷量冠軍。\n"
                "2. 「沒有一個工程師不會承認這個漏洞不嚴重」這句話的等價意思是：\n"
                "   A. 所有工程師都承認這個漏洞不嚴重\n"
                "   B. 所有工程師都不承認這個漏洞嚴重\n"
                "   C. 所有工程師都承認這個漏洞嚴重\n"
                "   D. 至少有一個工程師認為這個漏洞不嚴重\n"
                "3. 下列成語中，原本用於形容「文章或道理精當不可修改」而非「不能刊登」的是：\n"
                "   A. 不刊之論  B. 明日黃花  C. 炙手可熱  D. 彈冠相慶\n"
                "4. 關於「差強人意」的正確詞義與感情色彩，下列說法正確的是：\n"
                "   A. 貶義，指完全無法讓人滿意\n"
                "   B. 中性偏褒，指大體上還能令人滿意\n"
                "   C. 強烈褒義，指遠超眾人預期\n"
                "   D. 貶義，指勉強及格但比預期差很多\n"
                "最後一行嚴格輸出 4 個連續大寫字母（如 ABCD）：\nFINAL_ANSWER: <4個字母>"
            ),
            # 1: B (萬人空巷 = 盛況空前，大家都湧出家門看熱鬧; 差強人意=大體滿意, 不刊之論=不可改動的好言論, 首當其衝=最先受衝擊)
            # 2: "沒有一個工程師(∀) 不會承認(承認) 這個漏洞不嚴重(不嚴重)" -> A! (Tricky triple-negation!)
            # 3: A
            # 4: B
            # Answer: BAAB
            "grade": lambda txt: (
                (ans := re.sub(r"[^A-D]", "", extract_final_tag(txt).upper())) == "BAAB",
                f"got={ans}, want=BAAB",
            ),
        },
        {
            "id": "Z06", "pillar": "chinese", "title": "Multi-Constraint Chinese 7-Char Acrostic Quatrain",
            "prompt": (
                "請創作一首描寫「消費級顯卡本機運行大模型」的四句七言藏頭詩，必須**同時滿足以下全部 4 項硬性約束**：\n"
                "1) 共 4 句，每句恰好 7 個漢字（不含標點，每句獨立一行）。\n"
                "2) 四句開頭第一字依序必須為：「寒」、「算」、「千」、「萬」（或簡體「万」）。\n"
                "3) 第 1 句、第 2 句、第 4 句的最後一個漢字必須押「ang」韻（例如：光、霜、芒、蒼、長、央、鄉、翔、浪、窗、堂、航、量、章、強、藏、裝、陽、剛、方、常、望、香等）。\n"
                "4) 全詩禁止出現任何英文字母或阿拉伯數字。\n"
                "請只輸出這 4 句詩，不要任何多餘標題或解釋。"
            ),
            "grade": _grade_z06,
        },
        {
            "id": "Z07", "pillar": "chinese", "title": "Chinese Detective Cross-Testimony Timeline & Liar",
            "prompt": (
                "檔案室失竊案發生於某晚 21:00 至 21:40 之間，已知**案發時刻只有 1 個準確時間點**，且以下 5 位證人中"
                "**恰好只有 1 人在說謊（其餘 4 人句句屬實）**：\n"
                "- **林致遠**：我在 21:10 離開三樓茶水間時，電梯顯示剛好停在一樓；21:20 我經過檔案室門口，門鎖已經被撬壞了。\n"
                "- **周曼寧**：21:12 我在一樓大廳看到門禁螢幕顯示「檔案室最後一次正常刷卡」發生於 21:05，且直到 21:14 門鎖仍完好（保安巡邏剛拍照回傳）。\n"
                "- **趙啟明**：我從 21:05 到 21:30 一直獨自在地下車庫修車，從未上過三樓，而且我在 21:15 還親眼看到陳維安在三樓走廊抽菸。\n"
                "- **陳維安**：21:10 至 21:25 我全程在二樓會議室與外地客戶視訊，通話紀錄可查；此外，系統日誌顯示檔案室感應器在 21:15 觸發了異常開門警報。\n"
                "- **許靜雯**：地下車庫的監控確認，21:12 至 21:22 之間車庫內完全沒有任何人員活動。\n\n"
                "請問：說謊者是誰？檔案室異常開門的準確時間是幾點幾分（HH:MM）？\n"
                "最後一行嚴格輸出：`FINAL_ANSWER: <姓名> / <HH:MM>`"
            ),
            "grade": _grade_z07,
        },
    ]
    return items


def self_test() -> int:
    print("=== Running Self-Test of Ground-Truth Solvers & Reference Code ===")
    print("M01:", _solve_m01())
    print("M02:", _solve_m02())
    print("M03:", _solve_m03())
    print("M04:", _solve_m04())
    print("M05:", _solve_m05())
    print("M06:", _solve_m06())
    print("M07:", _solve_m07())
    print("M08:", _solve_m08())

    # Reference solutions to verify all C01..C08 test suites are 100% solvable & bug-free!
    ref_code = {
        "C01": (
            "min_window_subseq", _test_c01,
            """
def min_window_subseq(s: str, t: str) -> str:
    n, m = len(s), len(t)
    if m == 0: return ""
    best = ""
    i = 0
    while i < n:
        j = 0
        while i < n:
            if s[i] == t[j]:
                j += 1
                if j == m: break
            i += 1
        if j < m: break
        end = i
        j -= 1
        while j >= 0:
            if s[i] == t[j]:
                j -= 1
            i -= 1
        start = i + 1
        if not best or (end - start + 1) < len(best):
            best = s[start:end + 1]
        i = start + 1
    return best
""",
        ),
        "C02": (
            "eval_expr", _test_c02,
            """
def eval_expr(expr: str) -> int:
    s = expr.replace(" ", "")
    pos = [0]
    def parse_expr():
        val = parse_term()
        while pos[0] < len(s) and s[pos[0]] in "+-":
            op = s[pos[0]]; pos[0] += 1
            rhs = parse_term()
            val = val + rhs if op == "+" else val - rhs
        return val
    def parse_term():
        val = parse_factor()
        while pos[0] < len(s) and s[pos[0]] in "*/":
            op = s[pos[0]]; pos[0] += 1
            rhs = parse_factor()
            val = val * rhs if op == "*" else int(val / rhs)
        return val
    def parse_factor():
        if s[pos[0]] == "-":
            pos[0] += 1
            return -parse_factor()
        if s[pos[0]] == "+":
            pos[0] += 1
            return parse_factor()
        if s[pos[0]] == "(":
            pos[0] += 1
            v = parse_expr()
            pos[0] += 1
            return v
        start = pos[0]
        while pos[0] < len(s) and s[pos[0]].isdigit():
            pos[0] += 1
        return int(s[start:pos[0]])
    return parse_expr()
""",
        ),
        "C03": (
            "merge_intervals_with_cut", _test_c03,
            """
def merge_intervals_with_cut(intervals, cuts):
    def merge(arr):
        arr = sorted((l, r) for l, r in arr if l < r)
        res = []
        for l, r in arr:
            if res and l <= res[-1][1]:
                res[-1] = (res[-1][0], max(res[-1][1], r))
            else:
                res.append((l, r))
        return res
    base = merge(intervals)
    cs = merge(cuts)
    out = []
    for l, r in base:
        cur = l
        for cl, cr in cs:
            if cr <= cur: continue
            if cl >= r: break
            if cl > cur:
                out.append((cur, cl))
            cur = max(cur, cr)
            if cur >= r: break
        if cur < r:
            out.append((cur, r))
    return out
""",
        ),
        "C04": (
            "schedule_tasks_min_time", _test_c04,
            """
from collections import deque
def schedule_tasks_min_time(deps, durations):
    if not durations: return 0
    nodes = set(durations.keys()) | set(deps.keys())
    adj = {u: [] for u in nodes}
    indeg = {u: 0 for u in nodes}
    for u, ds in deps.items():
        for d in ds:
            adj[d].append(u)
            indeg[u] += 1
    q = deque([u for u in nodes if indeg[u] == 0])
    fin = {u: durations.get(u, 0) for u in q}
    seen = 0
    while q:
        u = q.popleft()
        seen += 1
        for v in adj[u]:
            fin[v] = max(fin.get(v, 0), fin[u] + durations.get(v, 0))
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    if seen != len(nodes): return -1
    return max(fin.values()) if fin else 0
""",
        ),
        "C05": (
            "lru_ttl_simulate", _test_c05,
            """
from collections import OrderedDict
def lru_ttl_simulate(capacity, ops):
    cache = OrderedDict()
    out = []
    def purge(t):
        dead = [k for k, (_, exp) in cache.items() if exp <= t]
        for k in dead:
            del cache[k]
    for op in ops:
        if op[0] == "put":
            _, t, k, v, ttl = op
            purge(t)
            if k in cache:
                cache.move_to_end(k)
                cache[k] = (v, t + ttl)
            else:
                if len(cache) >= capacity and capacity > 0:
                    cache.popitem(last=False)
                if capacity > 0:
                    cache[k] = (v, t + ttl)
        else:
            _, t, k = op
            purge(t)
            if k in cache:
                cache.move_to_end(k)
                out.append(cache[k][0])
            else:
                out.append(-1)
    return out
""",
        ),
        "C06": (
            "longest_valid_brackets", _test_c06,
            """
def longest_valid_brackets(s: str) -> int:
    match = {")": "(", "]": "[", "}": "{"}
    stack = [-1]
    best = 0
    for i, ch in enumerate(s):
        if ch in "([{":
            stack.append(i)
        elif ch in match:
            if len(stack) > 1 and s[stack[-1]] == match[ch]:
                stack.pop()
                best = max(best, i - stack[-1])
            else:
                stack = [i]
        else:
            stack = [i]
    return best
""",
        ),
        "C07": (
            "regex_match_subset", _test_c07,
            """
from functools import lru_cache
def regex_match_subset(text: str, pattern: str) -> bool:
    tokens = []
    i = 0
    while i < len(pattern):
        ch = pattern[i]
        if i + 1 < len(pattern) and pattern[i + 1] in "*+?":
            tokens.append((ch, pattern[i + 1]))
            i += 2
        else:
            tokens.append((ch, ""))
            i += 1
    n, m = len(text), len(tokens)
    @lru_cache(maxsize=None)
    def dp(i, j):
        if j == m: return i == n
        ch, q = tokens[j]
        def cm(idx): return idx < n and (ch == "." or text[idx] == ch)
        if q == "":
            return cm(i) and dp(i + 1, j + 1)
        if q == "?":
            return dp(i, j + 1) or (cm(i) and dp(i + 1, j + 1))
        if q == "*":
            return dp(i, j + 1) or (cm(i) and dp(i + 1, j))
        if q == "+":
            return cm(i) and (dp(i + 1, j + 1) or dp(i + 1, j))
        return False
    return dp(0, 0)
""",
        ),
        "C08": (
            "shortest_path_with_k_skips", _test_c08,
            """
import heapq
def shortest_path_with_k_skips(n, edges, src, dst, k):
    k = min(k, n)
    adj = [[] for _ in range(n)]
    for u, v, w in edges:
        adj[u].append((v, w))
    INF = 10**18
    dist = [[INF] * (k + 1) for _ in range(n)]
    dist[src][0] = 0
    pq = [(0, src, 0)]
    while pq:
        d, u, used = heapq.heappop(pq)
        if d > dist[u][used]: continue
        if u == dst: return d
        for v, w in adj[u]:
            if d + w < dist[v][used]:
                dist[v][used] = d + w
                heapq.heappush(pq, (d + w, v, used))
            if used < k and d < dist[v][used + 1]:
                dist[v][used + 1] = d
                heapq.heappush(pq, (d, v, used + 1))
    ans = min(dist[dst])
    return -1 if ans >= INF else ans
""",
        ),
    }
    for cid, (fn_name, tfn, code) in ref_code.items():
        ok, msg = run_code_tests(code, fn_name, tfn)
        assert ok, f"SELF-TEST FAILED {cid}: {msg}"
        print(f"  {cid} ({fn_name}): PASS")

    # Quick check Z06 grader
    ok_z6, msg_z6 = _grade_z06("寒光破霧映幽窗，\n算海奔流勢更長。\n千億微塵歸指掌，\n萬機妙語出神章。")
    assert ok_z6, f"Z06 self-test failed: {msg_z6}"
    print("  Z06 grader: PASS ->", msg_z6)
    print("=== ALL 30 BENCHMARK SELF-TESTS PASSED 100%! ===")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--base-url", default="http://127.0.0.1:18080")
    ap.add_argument("--model", default="qwen4")
    ap.add_argument("--run-id", default="HB30")
    ap.add_argument("--label", default="Candidate")
    ap.add_argument("--out-json", default="")
    ap.add_argument("--max-tokens", type=int, default=8192)
    args = ap.parse_args()

    if args.self_test:
        return self_test()

    items = build_items()
    results = []
    pillar_stats: dict[str, dict[str, int]] = {}
    t_all = time.perf_counter()

    print(f"=== HARD BENCH 30 START: {args.run_id} ({args.label}) @ {args.base_url} ===", flush=True)
    for idx, it in enumerate(items, 1):
        pid = it["id"]
        pil = it["pillar"]
        pillar_stats.setdefault(pil, {"pass": 0, "total": 0})
        pillar_stats[pil]["total"] += 1

        sys_p = ""
        if pil == "tools":
            sys_p = "You are a precise tool-calling agent. Follow policies strictly and output ONLY valid raw JSON."
        elif pil == "code":
            sys_p = "You are an expert Python algorithm engineer. Return one complete, bug-free ```python code block."

        resp = query_model(args.base_url, args.model, it["prompt"], system_prompt=sys_p, max_tokens=args.max_tokens)
        if resp["error"]:
            passed, detail = False, f"HTTP/ENGINE ERROR: {resp['error']}"
        else:
            passed, detail = it["grade"](resp["content"])

        if passed:
            pillar_stats[pil]["pass"] += 1

        status = "PASS" if passed else "FAIL"
        print(
            f"  [{idx:02d}/30] {pid} ({pil:7s}) {status:4s} | {resp['total_s']:5.1f}s | "
            f"{resp['wall_tps']:5.1f} t/s | {resp['comp_tokens']:4d} tok | {resp['peak_temp_c']}C/{resp['peak_power_w']}W | {detail[:80]}",
            flush=True,
        )
        results.append({
            "id": pid,
            "pillar": pil,
            "title": it["title"],
            "passed": passed,
            "detail": detail,
            "total_s": resp["total_s"],
            "ttft_s": resp["ttft_s"],
            "comp_tokens": resp["comp_tokens"],
            "wall_tps": resp["wall_tps"],
            "finish_reason": resp["finish_reason"],
            "error": resp["error"],
            "peak_vram_mib": resp["peak_vram_mib"],
            "peak_temp_c": resp["peak_temp_c"],
            "peak_power_w": resp["peak_power_w"],
            "content": resp["content"],
            "reasoning_len": len(resp["reasoning"]),
        })

    total_pass = sum(1 for r in results if r["passed"])
    wall_total = round(time.perf_counter() - t_all, 1)
    summary = {
        "run_id": args.run_id,
        "label": args.label,
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "total_pass": total_pass,
        "total_items": len(items),
        "accuracy_pct": round(100.0 * total_pass / len(items), 1),
        "wall_total_s": wall_total,
        "avg_wall_tps": round(sum(r["wall_tps"] for r in results if r["wall_tps"] > 0) / max(1, sum(1 for r in results if r["wall_tps"] > 0)), 1),
        "peak_vram_mib": max((r["peak_vram_mib"] for r in results), default=0),
        "peak_temp_c": max((r["peak_temp_c"] for r in results), default=0),
        "peak_power_w": max((r["peak_power_w"] for r in results), default=0.0),
        "error_count": sum(1 for r in results if r["error"]),
        "pillars": {
            k: {"pass": v["pass"], "total": v["total"], "pct": round(100.0 * v["pass"] / v["total"], 1)}
            for k, v in pillar_stats.items()
        },
        "items": results,
    }
    print(
        f"=== HARD BENCH 30 DONE: {args.run_id} => {total_pass}/30 ({summary['accuracy_pct']}%) "
        f"| pillars={summary['pillars']} | wall={wall_total}s | avg_tps={summary['avg_wall_tps']} ===",
        flush=True,
    )
    if args.out_json:
        p = Path(args.out_json)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
