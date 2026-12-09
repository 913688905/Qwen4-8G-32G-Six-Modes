#!/usr/bin/env python3
"""Targeted clean run of C2_Basalt_Std and C4_Basalt_Ext with stop=['</html>'] and max_tokens=14500
so Basalt stops immediately upon closing </html> (preventing post-</html> regeneration & v0.7.1 >15K timeout)."""

from __future__ import annotations

import json
import sys
import time
import requests

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.path.insert(0, r"<BENCH_DATA_ROOT>\_bench_suite")
import run_5champions_pelican20 as r5  # noqa: E402

SUMMARY_PATH = r5.OUT_DIR / "pelican20_5champions_summary.json"


def patched_post_chat(model_id, messages, *, max_tokens, temperature, reasoning_effort, timeout_s=600):
    mt = 14500 if max_tokens >= 10000 else max_tokens
    payload: dict = {
        "model": model_id,
        "messages": messages,
        "max_tokens": mt,
        "temperature": temperature,
        "top_p": 0.85 if reasoning_effort == "off" else 0.9,
        "reasoning_effort": reasoning_effort,
        "stream": False,
    }
    if reasoning_effort == "off":
        payload["chat_template_kwargs"] = {"enable_thinking": False}
    if max_tokens >= 10000:
        payload["stop"] = ["</html>", "</HTML>"]

    t0 = time.perf_counter()
    r = requests.post(
        f"{r5.BASE_URL}/v1/chat/completions",
        json=payload,
        timeout=timeout_s,
        proxies=r5.NO_PROXY,
    )
    elapsed = time.perf_counter() - t0
    r.raise_for_status()
    j = r.json()
    choice = (j.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    content = msg.get("content") or ""
    finish = choice.get("finish_reason")
    # If stopped cleanly on </html>, re-append closing tag cleanly
    if max_tokens >= 10000 and finish == "stop" and "<html" in content.lower() and "</html>" not in content.lower():
        content = content.rstrip() + "\n</html>\n```"
    usage = j.get("usage") or {}
    comp_tok = int(usage.get("completion_tokens") or 0)
    prompt_tok = int(usage.get("prompt_tokens") or 0)
    timings = j.get("timings") or {}
    pred_tps = timings.get("predicted_per_second")
    wall_tps = round(comp_tok / elapsed, 2) if elapsed > 0 and comp_tok > 0 else 0.0
    return {
        "content": content,
        "reasoning": msg.get("reasoning_content") or "",
        "finish_reason": finish,
        "prompt_tokens": prompt_tok,
        "completion_tokens": comp_tok,
        "elapsed_s": round(elapsed, 2),
        "wall_tps": wall_tps,
        "timings_tps": round(float(pred_tps), 2) if pred_tps else None,
    }


def main() -> int:
    r5.post_chat_direct = patched_post_chat
    data = json.loads(SUMMARY_PATH.read_text(encoding="utf-8"))
    records = data.get("records") or []
    by_id = {r["id"]: i for i, r in enumerate(records)}

    targets = [
        {
            "id": "C2_Basalt_Std",
            "label": "② 標準・Basalt 第一（HB10：NVFP4 + MTP・128K・全場最高智商 90.0%）",
            "short_title": "② 標準・Basalt 第一 (HB10)",
            "engine_kind": "basalt",
            "basalt_overrides": {
                "drafter": "mtp", "spec": 8, "vram-reserve-mib": 896,
                "adapt-every": 1, "adapt-swaps": 12, "adapt-decay": 0.85, "pool-workers": 11,
            },
            "html_filename": "02_標準Basalt_HB10_鹈鹕测试.html",
        },
        {
            "id": "C4_Basalt_Ext",
            "label": "④ 極限・Basalt 第一（HB9：NVFP4 + DFlash2・128K・峰值 189.3 / 讀題 5948）",
            "short_title": "④ 極限・Basalt 第一 (HB9)",
            "engine_kind": "basalt",
            "basalt_overrides": {
                "drafter": "dflash2", "spec": 5, "vram-reserve-mib": 1152,
                "adapt-every": 64, "adapt-swaps": 64, "adapt-decay": 0.70, "pool-workers": 11,
            },
            "html_filename": "04_極限Basalt_HB9_鹈鹕测试.html",
        },
    ]

    for sp in targets:
        rec = r5.run_champion(sp)
        idx = by_id.get(sp["id"])
        if idx is not None:
            records[idx] = rec
        else:
            records.append(rec)
        SUMMARY_PATH.write_text(
            json.dumps({"records": records, "updated_at": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    print("DONE C2 & C4 CLEAN STOP-TAG RUN!", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
