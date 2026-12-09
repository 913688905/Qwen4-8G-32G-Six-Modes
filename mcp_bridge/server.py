#!/usr/bin/env python3
"""Lightweight zero-dependency MCP server bridging Antigravity <-> local Qwen4-35B-A3B
(Strata 0.1.77 + Basalt 0.7.1 6-Mode Switcher on 127.0.0.1:8080)."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

SERVER_NAME = "qwen4-local"
SERVER_VERSION = "2.1.0"
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

BASE_URL = os.environ.get("QWEN4_BASE_URL", "http://127.0.0.1:8080").rstrip("/")
PORT = int(BASE_URL.rsplit(":", 1)[-1].split("/")[0]) if ":" in BASE_URL else 8080
API_KEY = os.environ.get("QWEN4_API_KEY", "strata-local")
DEFAULT_MODE = os.environ.get("QWEN4_DEFAULT_MODE", "1_std_strata")
IDLE_UNLOAD_S = int(os.environ.get("QWEN4_IDLE_UNLOAD_S", "300"))
REQUEST_TIMEOUT = int(os.environ.get("QWEN4_TIMEOUT_S", "600"))

SWITCHER_DIR = Path(
    os.environ.get(
        "QWEN4_SWITCHER_DIR",
        r"<SWITCHER_DIR>",
    )
)
if str(SWITCHER_DIR) not in sys.path:
    sys.path.insert(0, str(SWITCHER_DIR))
import qwen4_mode_switcher as sw  # noqa: E402

# Bypass system HTTP/SOCKS proxy unconditionally for 127.0.0.1
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
_INFER_LOCK = threading.Lock()

LEGACY_PRESET_MAP = {
    "qwen4-iq3": "1_std_strata",
    "qwen4-compact": "1_std_strata",
    "default": "1_std_strata",
}

ALL_MODE_ENUM = [
    "1_std_strata",
    "2_std_basalt",
    "3_ext_strata",
    "4_ext_basalt",
    "5_ctx_1m",
    "5b_ctx_512k",
    "6_human_q4",
    "auto",
]


def _log(msg: str) -> None:
    sys.stderr.write(f"[{SERVER_NAME}] {msg}\n")
    sys.stderr.flush()


def _http_json(
    path: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    timeout: int = 30,
) -> dict[str, Any]:
    url = f"{BASE_URL}{path}"
    headers = {"Accept": "application/json"}
    if API_KEY:
        headers["Authorization"] = f"Bearer {API_KEY}"
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            return json.loads(raw) if raw.strip() else {"ok": True}
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"HTTP {e.code} on {path}: {body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(
            f"Cannot reach local Qwen4 server at {BASE_URL} ({e.reason}). "
            f"Call qwen4_control(action='switch_mode', mode='1_std_strata') first."
        ) from e


def _get_health() -> dict[str, Any]:
    try:
        return _http_json("/health", timeout=5)
    except Exception:
        return {}


def _get_active_state() -> dict[str, Any]:
    if sw.ACTIVE_STATE_PATH.is_file():
        try:
            st = json.loads(sw.ACTIVE_STATE_PATH.read_text(encoding="utf-8"))
            if int(st.get("port", -1)) == PORT:
                return st
        except Exception:
            pass
    return {}


def _is_server_up() -> bool:
    try:
        with _OPENER.open(f"{BASE_URL}/health", timeout=2) as r:
            return r.status == 200
    except Exception:
        return False


def _ensure_mode(
    requested_mode: str | None = None,
    *,
    task: str = "daily",
    est_context_tokens: int = 0,
    reasoning_effort: str = "off",
    eager: bool = False,
) -> str:
    """Ensure local server is up and running the desired mode (auto-switching if needed)."""
    active = _get_active_state()
    current_mode = active.get("mode")

    if requested_mode:
        raw_m = requested_mode.strip().lower()
        if raw_m == "auto":
            rec = sw.recommend_mode(
                task=task,
                context_tokens=est_context_tokens,
                prefer_iq=(reasoning_effort in ("high", "xhigh")),
            )
            target_mode = rec["mode"]
        else:
            mapped = LEGACY_PRESET_MAP.get(raw_m, raw_m)
            target_mode = sw.resolve_mode_name(mapped)
    else:
        if _is_server_up():
            # If current context is too small for an incoming huge request, auto-upgrade to 512k/1m
            cur_ctx = int(active.get("max_context") or _get_health().get("max_context") or 131072)
            if est_context_tokens > cur_ctx - 4096:
                target_mode = "5_ctx_1m" if est_context_tokens > 480_000 else "5b_ctx_512k"
            else:
                return str(current_mode or "external")
        else:
            target_mode = sw.resolve_mode_name(DEFAULT_MODE)

    if _is_server_up() and current_mode == target_mode:
        return target_mode

    _log(f"switching local Qwen4 mode -> {target_mode} (prev={current_mode}, port={PORT})")
    sw.switch_mode(
        target_mode,
        port=PORT,
        eager=eager,
        idle_unload=IDLE_UNLOAD_S,
    )
    return target_mode


def _detect_model_id() -> str:
    st = _get_active_state()
    if st.get("model_id"):
        return str(st["model_id"])
    health = _get_health()
    if health.get("model"):
        return str(health["model"])
    try:
        models = _http_json("/v1/models", timeout=5)
        items = models.get("data") or []
        if items and items[0].get("id"):
            return str(items[0]["id"])
    except Exception:
        pass
    return "qwen4-35b-a3b-gsq-rco-iq3_xxs"


def _detect_max_context() -> int:
    st = _get_active_state()
    if st.get("max_context"):
        return int(st["max_context"])
    health = _get_health()
    if health.get("max_context"):
        return int(health["max_context"])
    return 131072


def _normalize_effort(effort: str | None) -> str:
    e = str(effort or "off").strip().lower()
    if e in ("none", "false", "0", "disable", "disabled"):
        return "off"
    if e in ("medium", "med"):
        return "low"
    if e in ("off", "low", "high", "xhigh"):
        return e
    return "off"


def _default_max_tokens(effort: str, requested: int | None) -> int:
    if requested is not None and int(requested) > 0:
        val = int(requested)
        if effort == "low" and val < 1024:
            return 1024
        if effort in ("high", "xhigh") and val < 2048:
            return 2048
        return val
    return {"off": 1024, "low": 2048, "high": 4096, "xhigh": 6144}.get(effort, 1024)


def _chat_completion(
    messages: list[dict[str, str]],
    reasoning_effort: str = "off",
    max_tokens: int | None = None,
    temperature: float | None = None,
    json_mode: bool = False,
    include_reasoning: bool = False,
    mode: str | None = None,
    task_hint: str = "daily",
) -> dict[str, Any]:
    effort = _normalize_effort(reasoning_effort)
    est_chars = sum(len(m.get("content") or "") for m in messages)
    est_tokens = int(est_chars / 1.7)

    with _INFER_LOCK:
        active_mode = _ensure_mode(
            mode,
            task=task_hint,
            est_context_tokens=est_tokens,
            reasoning_effort=effort,
        )
        mtok = _default_max_tokens(effort, max_tokens)
        temp = (
            float(temperature)
            if temperature is not None
            else (0.7 if effort == "off" else 1.0)
        )
        model_id = _detect_model_id()
        payload: dict[str, Any] = {
            "model": model_id,
            "messages": messages,
            "max_tokens": mtok,
            "temperature": temp,
            "top_p": 0.8 if effort == "off" else 0.95,
            "reasoning_effort": effort,
        }
        if effort == "off":
            payload["chat_template_kwargs"] = {"enable_thinking": False}
        if json_mode:
            payload["response_format"] = {"type": "json_object"}

        t0 = time.perf_counter()
        res = _http_json(
            "/v1/chat/completions",
            method="POST",
            payload=payload,
            timeout=REQUEST_TIMEOUT,
        )
        elapsed = time.perf_counter() - t0

        choice = (res.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        content = (msg.get("content") or "").strip()
        reasoning = (msg.get("reasoning_content") or "").strip()
        finish = choice.get("finish_reason", "unknown")
        usage = res.get("usage") or {}

        # Fallback if thinking exhausted max_tokens leaving empty content
        if not content and finish == "length" and effort != "off":
            _log("Empty content due to reasoning cap; retrying with reasoning_effort=off")
            payload["reasoning_effort"] = "off"
            payload["chat_template_kwargs"] = {"enable_thinking": False}
            payload["temperature"] = 0.7
            payload["top_p"] = 0.8
            t1 = time.perf_counter()
            res = _http_json(
                "/v1/chat/completions",
                method="POST",
                payload=payload,
                timeout=REQUEST_TIMEOUT,
            )
            elapsed += time.perf_counter() - t1
            choice = (res.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            content = (msg.get("content") or "").strip()
            reasoning = (msg.get("reasoning_content") or "").strip()
            finish = f"{choice.get('finish_reason', 'unknown')} (fallback_effort_off)"
            usage = res.get("usage") or {}

    return {
        "mode": active_mode,
        "model": res.get("model") or model_id,
        "content": content,
        "reasoning": reasoning if include_reasoning else "",
        "finish_reason": finish,
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "elapsed_s": round(elapsed, 2),
        "effort": effort,
    }


def _read_text_file(path_str: str) -> str:
    p = Path(path_str)
    if not p.is_file():
        raise FileNotFoundError(f"File not found: {path_str}")
    raw = p.read_bytes()
    for enc in ("utf-8", "utf-8-sig", "gb18030", "cp936", "latin-1"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _tool_chat(args: dict[str, Any]) -> str:
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ValueError("prompt is required")
    messages: list[dict[str, str]] = []
    system = str(args.get("system") or "").strip()
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})

    out = _chat_completion(
        messages=messages,
        reasoning_effort=args.get("reasoning_effort", "off"),
        max_tokens=args.get("max_tokens"),
        temperature=args.get("temperature"),
        json_mode=bool(args.get("json_mode", False)),
        include_reasoning=bool(args.get("include_reasoning", False)),
        mode=args.get("mode"),
        task_hint="chat",
    )
    parts = []
    if out["reasoning"]:
        parts.append(f"<reasoning>\n{out['reasoning']}\n</reasoning>\n")
    parts.append(out["content"] or "(empty response)")
    meta = (
        f"\n\n---\n[qwen4-local | mode={out['mode']} | model={out['model']} | effort={out['effort']} | "
        f"finish={out['finish_reason']} | in={out['prompt_tokens']} out={out['completion_tokens']} | "
        f"elapsed={out['elapsed_s']}s]"
    )
    return "".join(parts) + meta


def _tool_analyze_files(args: dict[str, Any]) -> str:
    paths = args.get("paths") or []
    if isinstance(paths, str):
        paths = [paths]
    if not paths:
        raise ValueError("paths must be a non-empty list of file paths")
    instruction = str(args.get("instruction") or "").strip()
    if not instruction:
        raise ValueError("instruction is required")

    # Pre-read files to estimate total tokens for auto-mode routing (128K vs 512K vs 1M!)
    raw_files: list[tuple[str, str]] = [(str(fp), _read_text_file(str(fp))) for fp in paths]
    total_raw_chars = sum(len(t) for _, t in raw_files)
    est_tokens = int(total_raw_chars / 1.7) + 1000

    req_mode = args.get("mode")
    if req_mode is None and est_tokens > 118_000:
        # Auto-upgrade context mode seamlessly when huge files are passed
        req_mode = "5_ctx_1m" if est_tokens > 480_000 else "5b_ctx_512k"

    with _INFER_LOCK:
        active_mode = _ensure_mode(
            req_mode,
            task="longctx" if est_tokens > 118_000 else "analyze",
            est_context_tokens=est_tokens,
            reasoning_effort=_normalize_effort(args.get("reasoning_effort", "off")),
        )
        max_ctx = _detect_max_context()

    auto_cap = max(8000, int((max_ctx - 6144) * 1.8))
    char_limit = min(int(args.get("max_input_chars") or auto_cap), auto_cap)

    chunks: list[str] = []
    total_chars = 0
    truncated_files: list[str] = []
    for fp, text in raw_files:
        remaining = char_limit - total_chars
        if remaining <= 200:
            truncated_files.append(f"{fp} (skipped: context budget full)")
            continue
        if len(text) > remaining:
            text = text[:remaining] + "\n...[TRUNCATED TO FIT CONTEXT]..."
            truncated_files.append(f"{fp} (truncated to {remaining} chars)")
        chunks.append(f"=== FILE: {fp} ===\n{text}\n")
        total_chars += len(text)

    combined = "\n".join(chunks)
    system = (
        "You are a precise local technical analyst. Base your answer strictly on the provided files. "
        "Be concise, structured, and cite filenames/line clues when relevant."
    )
    user_prompt = f"{instruction}\n\n{combined}"
    out = _chat_completion(
        messages=[
            {"role": "system", "content": system},
            {"role": "user", "content": user_prompt},
        ],
        reasoning_effort=args.get("reasoning_effort", "off"),
        max_tokens=args.get("max_tokens") or 2048,
        temperature=args.get("temperature"),
        json_mode=bool(args.get("json_mode", False)),
        mode=active_mode,
    )
    note = f"\nTruncated: {', '.join(truncated_files)}" if truncated_files else ""
    meta = (
        f"\n\n---\n[qwen4-local analyze_files | mode={out['mode']} | files={len(paths)} | "
        f"chars={total_chars}/{char_limit} | ctx={max_ctx} | effort={out['effort']} | "
        f"in={out['prompt_tokens']} out={out['completion_tokens']} | elapsed={out['elapsed_s']}s]{note}"
    )
    return (out["content"] or "(empty response)") + meta


def _tool_batch(args: dict[str, Any]) -> str:
    items = args.get("items") or []
    if not isinstance(items, list) or not items:
        raise ValueError("items must be a non-empty list of strings")
    if len(items) > 50:
        raise ValueError("items capped at 50 per call to avoid overly long stalls")
    instruction = str(args.get("instruction") or "").strip()
    if not instruction:
        raise ValueError("instruction is required")

    effort = _normalize_effort(args.get("reasoning_effort", "off"))
    max_tok = int(args.get("max_tokens_per_item") or 512)
    json_mode = bool(args.get("json_mode", False))
    mode = args.get("mode")

    results: list[dict[str, Any]] = []
    t_start = time.perf_counter()
    active_mode = None
    for idx, item in enumerate(items):
        out = _chat_completion(
            messages=[
                {"role": "system", "content": instruction},
                {"role": "user", "content": str(item)},
            ],
            reasoning_effort=effort,
            max_tokens=max_tok,
            json_mode=json_mode,
            mode=mode if idx == 0 else None,
            task_hint="batch",
        )
        active_mode = out["mode"]
        results.append(
            {
                "index": idx,
                "output": out["content"],
                "finish_reason": out["finish_reason"],
                "elapsed_s": out["elapsed_s"],
            }
        )
    total_s = round(time.perf_counter() - t_start, 2)
    return json.dumps(
        {"mode": active_mode, "count": len(results), "total_elapsed_s": total_s, "results": results},
        ensure_ascii=False,
        indent=2,
    )


def _tool_control(args: dict[str, Any]) -> str:
    action = str(args.get("action") or "status").strip().lower()

    if action == "list_modes":
        reg = sw.load_registry()
        return json.dumps(
            {
                "default_mode": reg["default_mode"],
                "modes": reg["modes"],
                "future_dlc": reg.get("future_dlc"),
            },
            ensure_ascii=False,
            indent=2,
        )

    if action == "status":
        st = sw.get_status(PORT)
        metrics_summary: dict[str, Any] = {}
        try:
            m = _http_json("/metrics", timeout=5)
            eng = m.get("engine") or {}
            reqs = [
                {
                    "finish": r.get("finish"),
                    "prompt_tokens": r.get("prompt_tokens"),
                    "output_tokens": r.get("output_tokens"),
                    "decode_tok_s": r.get("decode_tok_s"),
                    "duration_s": r.get("duration_s"),
                    "hit_rate": r.get("hit_rate"),
                }
                for r in (m.get("requests") or [])[:5]
            ]
            metrics_summary = {
                "engine_model": eng.get("model"),
                "vram_experts": eng.get("vram_experts"),
                "host_experts": eng.get("host_experts"),
                "recent_requests": reqs,
            }
        except Exception:
            pass
        st["metrics"] = metrics_summary
        return json.dumps(st, ensure_ascii=False, indent=2)

    if action in ("switch_mode", "start_preset"):
        raw_mode = str(args.get("mode") or args.get("preset") or DEFAULT_MODE).strip()
        eager = bool(args.get("eager", False))
        idle_s = int(args.get("idle_unload_s") or IDLE_UNLOAD_S)
        rec = None
        if raw_mode.lower() == "auto":
            rec = sw.recommend_mode(
                task=str(args.get("task") or "daily"),
                context_tokens=int(args.get("context_tokens") or 0),
                prefer_iq=bool(args.get("prefer_iq", False)),
                prefer_speed=bool(args.get("prefer_speed", False)),
                low_vram=bool(args.get("low_vram", False)),
            )
            target = rec["mode"]
        else:
            target = LEGACY_PRESET_MAP.get(raw_mode.lower(), raw_mode)
        with _INFER_LOCK:
            res = sw.switch_mode(target, port=PORT, eager=eager, idle_unload=idle_s)
        if rec:
            res["auto_recommendation"] = rec
        return json.dumps(res, ensure_ascii=False, indent=2)

    if action == "load":
        with _INFER_LOCK:
            if not _is_server_up():
                sw.switch_mode(DEFAULT_MODE, port=PORT, eager=True, idle_unload=IDLE_UNLOAD_S)
                return json.dumps({"action": "load", "started_default": DEFAULT_MODE, "gpu": sw.query_gpu()}, ensure_ascii=False, indent=2)
            res = _http_json("/load", method="POST", payload={}, timeout=240)
            return json.dumps({"action": "load", "result": res, "gpu": sw.query_gpu()}, ensure_ascii=False, indent=2)

    if action == "unload":
        with _INFER_LOCK:
            return json.dumps(sw.unload_server(PORT), ensure_ascii=False, indent=2)

    if action == "stop":
        with _INFER_LOCK:
            return json.dumps(sw.stop_server(PORT), ensure_ascii=False, indent=2)

    raise ValueError(f"Unknown action: {action}")


TOOLS = [
    {
        "name": "qwen4_chat",
        "description": (
            "Ask local Qwen4-35B-A3B on 127.0.0.1:8080 (zero cloud cost, 100% private) with 5-Champion Mode Switcher. "
            "Supports optional `mode`: '1_std_strata' (default daily/prose, 2G free VRAM), '2_std_basalt' (90% IQ king), "
            "'3_ext_strata' (134.8 t/s zero-timeout speed king), '4_ext_basalt' (189 t/s peak), "
            "'5_ctx_1m' (native 1M context), '5b_ctx_512k', or 'auto'."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "User prompt to send to local Qwen4."},
                "system": {"type": "string", "description": "Optional system instruction."},
                "mode": {
                    "type": "string",
                    "description": "Optional champion mode ID/alias or 'auto' (e.g. '1_std_strata', '2_std_basalt', '3_ext_strata', '4_ext_basalt', '5_ctx_1m', '5b_ctx_512k', 'auto').",
                },
                "reasoning_effort": {
                    "type": "string",
                    "enum": ["off", "low", "high", "xhigh"],
                    "default": "off",
                    "description": "Thinking effort. Use 'off' for fast direct output; 'low'/'high' for complex analysis.",
                },
                "max_tokens": {"type": "integer", "description": "Maximum completion tokens (auto-sized if omitted)."},
                "temperature": {"type": "number", "description": "Sampling temperature (default 0.7 off, 1.0 thinking)."},
                "json_mode": {"type": "boolean", "default": False, "description": "Force valid JSON object output."},
                "include_reasoning": {"type": "boolean", "default": False, "description": "Include thinking trace in output."},
            },
            "required": ["prompt"],
        },
    },
    {
        "name": "qwen4_analyze_files",
        "description": (
            "Read local text/code/log/markdown files from disk and analyze them with local Qwen4-35B-A3B. "
            "Automatically upgrades to 512K (`5b_ctx_512k`) or native 1M (`5_ctx_1m`) mode when files exceed 128K tokens!"
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "paths": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "Absolute local file paths to read and analyze.",
                },
                "instruction": {"type": "string", "description": "What to extract, summarize, review, or answer."},
                "mode": {"type": "string", "description": "Optional mode override or 'auto'."},
                "reasoning_effort": {"type": "string", "enum": ["off", "low", "high", "xhigh"], "default": "off"},
                "max_tokens": {"type": "integer", "default": 2048},
                "max_input_chars": {"type": "integer"},
                "json_mode": {"type": "boolean", "default": False},
            },
            "required": ["paths", "instruction"],
        },
    },
    {
        "name": "qwen4_batch",
        "description": (
            "Process up to 50 text items sequentially using local Qwen4 at zero cloud cost. "
            "Pass mode='3_ext_strata' for maximum zero-timeout throughput (134.8 t/s)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "items": {"type": "array", "items": {"type": "string"}, "description": "List of input items (max 50)."},
                "instruction": {"type": "string", "description": "System instruction applied identically to each item."},
                "mode": {"type": "string", "description": "Optional mode override (e.g. '3_ext_strata')."},
                "reasoning_effort": {"type": "string", "enum": ["off", "low", "high"], "default": "off"},
                "max_tokens_per_item": {"type": "integer", "default": 512},
                "json_mode": {"type": "boolean", "default": False},
            },
            "required": ["items", "instruction"],
        },
    },
    {
        "name": "qwen4_control",
        "description": (
            "Control the local Qwen4 5-Champion Mode Switcher: list modes, check live status & GPU VRAM/Temp/Power, "
            "switch between Strata 0.1.77 and Basalt 0.7.1 modes (always unloading old engine to 0 MiB VRAM first), "
            "or unload/stop to free VRAM immediately for games/Blender."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "action": {
                    "type": "string",
                    "enum": ["status", "list_modes", "switch_mode", "load", "unload", "stop", "start_preset"],
                    "default": "status",
                },
                "mode": {
                    "type": "string",
                    "description": "Target mode or alias for switch_mode: '1_std_strata' (daily), '2_std_basalt' (iq), '3_ext_strata' (fast), '4_ext_basalt' (burst), '5_ctx_1m' (1m), '5b_ctx_512k' (512k), or 'auto'.",
                },
                "preset": {"type": "string", "description": "Legacy alias for mode."},
                "eager": {"type": "boolean", "default": False, "description": "Preload into VRAM immediately (default lazy for Strata)."},
                "idle_unload_s": {"type": "integer", "default": 300},
                "task": {"type": "string", "description": "Task hint when mode='auto' (daily|prose|iq|code|batch|burst|512k|1m)."},
                "context_tokens": {"type": "integer", "description": "Estimated context tokens when mode='auto'."},
                "prefer_iq": {"type": "boolean", "default": False},
                "prefer_speed": {"type": "boolean", "default": False},
                "low_vram": {"type": "boolean", "default": False},
            },
            "required": ["action"],
        },
    },
]

TOOL_HANDLERS = {
    "qwen4_chat": _tool_chat,
    "qwen4_analyze_files": _tool_analyze_files,
    "qwen4_batch": _tool_batch,
    "qwen4_control": _tool_control,
}


def _send(obj: dict[str, Any]) -> None:
    line = json.dumps(obj, ensure_ascii=False) + "\n"
    sys.stdout.buffer.write(line.encode("utf-8"))
    sys.stdout.buffer.flush()


def _handle_request(req: dict[str, Any]) -> None:
    req_id = req.get("id")
    method = req.get("method")
    params = req.get("params") or {}

    if method == "initialize":
        client_ver = str(params.get("protocolVersion") or SUPPORTED_PROTOCOLS[0])
        proto = client_ver if client_ver in SUPPORTED_PROTOCOLS else SUPPORTED_PROTOCOLS[0]
        _send(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "protocolVersion": proto,
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                },
            }
        )
        return

    if method in ("notifications/initialized", "notifications/cancelled"):
        return

    if method == "ping":
        if req_id is not None:
            _send({"jsonrpc": "2.0", "id": req_id, "result": {}})
        return

    if method == "tools/list":
        _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        return

    if method == "tools/call":
        name = params.get("name")
        arguments = params.get("arguments") or {}
        handler = TOOL_HANDLERS.get(name)
        if not handler:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Unknown tool: {name}"}],
                        "isError": True,
                    },
                }
            )
            return
        try:
            text = handler(arguments)
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": text}],
                        "isError": False,
                    },
                }
            )
        except Exception as exc:
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": f"Error in {name}: {exc}"}],
                        "isError": True,
                    },
                }
            )
        return

    if req_id is not None:
        _send(
            {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        )


def main() -> None:
    _log(f"ready v{SERVER_VERSION} (base={BASE_URL}, default_mode={DEFAULT_MODE})")
    for raw_line in sys.stdin.buffer:
        line = raw_line.decode("utf-8", errors="replace").strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as e:
            _log(f"invalid JSON: {e}")
            continue
        _handle_request(req)


if __name__ == "__main__":
    main()
