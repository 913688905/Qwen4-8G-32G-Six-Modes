"""Capture usage and first output timings, plus a byte range of the original engine log per turn."""
import hashlib
import json
import re
import time
from functools import lru_cache

import psutil

from paths import BENCH, MIB, load_module, remaining, stamp, write
from resources import stats
from routing import timeout_seconds


@lru_cache(maxsize=1)
def parser():
    return load_module(BENCH / "bench_runner.py", "_archived_parser")


def size(f):
    return f.stat().st_size if f.exists() else 0


def tail(f, offset=0):
    if not f.exists():
        return ""
    with f.open("rb") as fd:
        fd.seek(offset)
        return fd.read().decode("utf-8", "replace")


def message(text):
    return {"role": "user", "content": text}


def body(text, limit=512, effort="off"):
    data = dict(messages=[message(text)], max_tokens=limit, temperature=0, top_p=1)
    if effort:
        data["reasoning_effort"] = effort
    return data


def ask(engine, name, payload, *, estimate=None, timeout=None, save=True, on_event=None):
    if not re.fullmatch(r"[\w.-]+", name):
        raise ValueError("bad turn name")
    prompt = estimate or engine.info["max_context"]
    output = payload.get("max_tokens", 1024)
    if estimate is not None and estimate + output > engine.info["max_context"]:
        raise ValueError("input+output exceeds experiment context")
    timeout = timeout or timeout_seconds(prompt, engine.base, output)
    if remaining() < max(15, min(timeout, 10 + prompt/2100)):
        raise TimeoutError("insufficient time before stop")
    engine.check_available()
    data = {**payload, "model": engine.model, "stream": True, "stream_options": {"include_usage": True}}
    record = dict(name=name, time=stamp(), estimated_prompt=estimate, timeout_s=timeout,
                  sha256=hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest())
    offset = size(engine.engine_log)
    io_before = psutil.disk_io_counters(perdisk=True) if save else {}
    first = visible = end = None
    content, reasoning, usage, calls = [], [], {}, {}
    start_at = len(engine.rows)
    engine.phase = name
    begin = time.monotonic()
    engine.active_until = begin + timeout
    finished = False
    try:
        with engine.request("/v1/chat/completions", data, timeout, stream=True) as r:
            for line in r.iter_lines(chunk_size=1):
                if not line.startswith(b"data:"):
                    continue
                wire = line[5:].strip()
                if wire == b"[DONE]":
                    finished = True
                    break
                evt = json.loads(wire)
                if "error" in evt:
                    raise RuntimeError(str(evt["error"])[:400])
                if on_event is not None:
                    on_event(evt)
                if evt.get("usage"):
                    usage.update(evt["usage"])
                for choice in evt.get("choices", []):
                    delta = choice.get("delta", {})
                    think = delta.get("reasoning_content") or delta.get("reasoning")
                    text = delta.get("content")
                    if (think or text or delta.get("tool_calls")) and first is None:
                        first = time.monotonic() - begin
                    if think:
                        reasoning.append(think)
                    if text:
                        if visible is None:
                            visible = time.monotonic() - begin
                        content.append(text)
                    for call in delta.get("tool_calls") or []:
                        fn = call.get("function", {})
                        obj = calls.setdefault(call.get("index", 0), {"id": "", "type": "function",
                                                                      "function": {"name": "", "arguments": ""}})
                        if call.get("id"):
                            obj["id"] = call["id"]
                        for k in ("name", "arguments"):
                            obj["function"][k] += fn.get(k) or ""
                    end = choice.get("finish_reason") or end
        if not finished or not end:
            raise RuntimeError("incomplete stream")
    except BaseException as exc:
        record["error"] = (engine.abort or str(exc))[:600]
        raise
    finally:
        wall = time.monotonic() - begin
        engine.active_until = float("inf")
        engine.phase = "ready"
        if save:
            io_after = psutil.disk_io_counters(perdisk=True)
            record["all_process_disk_read_mib"] = {
                k:round((io_after[k].read_bytes - before.read_bytes)/MIB, 2)
                for k,before in io_before.items() if k in io_after}
            time.sleep(.15)
            text_log = tail(engine.engine_log, offset)
            log = parser().parse_engine_request_log(text_log)
            if engine.backend == "strata" and "file_blob_reads" in log:
                last = getattr(engine,"last_blob_count",0)
                engine.last_blob_count = log["file_blob_reads"]
                log["file_blob_delta"] = log["file_blob_reads"]-last if log["file_blob_reads"]>=last else None
            record.update(log_start=offset, log_end=size(engine.engine_log), log=log,
                          resources=stats(engine.rows[start_at:]))
        record.update(elapsed_s=round(wall, 4), ttft_s=round(first, 4) if first is not None else None,
                      wall_tps=round(usage.get("completion_tokens", 0) / max(.001,wall-(first or 0)), 1),
                      visible_s=round(visible, 4) if visible is not None else None,
                      answer="".join(content), reasoning="".join(reasoning), finish=end,
                      tool_calls=list(calls.values()), usage=usage)
        if save:
            write(engine.path / f"{name}.json", record)
    return record


def startup(engine):
    data = parser().parse_engine_startup_log(tail(engine.engine_log))
    write(engine.path/"startup.json", data)
    return data
