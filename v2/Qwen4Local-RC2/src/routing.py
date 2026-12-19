"""Deterministic P0-3 admission shared by local clients. Count before selecting or reusing."""
import json
import subprocess
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from paths import REG, SP, STRATA, profile, remaining, switcher

SAFE_128 = 118000
SAFE_512 = 480000
CAPS = {k: v["max_context"] for k, v in REG["modes"].items() if v.get("max_context")}
ALIASES = {"qwen4-iq3": "1_std_strata", "qwen4-compact": "1_std_strata", "default": "1_std_strata"}


class Capacity(ValueError):
    pass


@lru_cache(maxsize=1)
def original():
    return switcher()


def count_text(requests, base="1_std_strata"):
    """Tokenize complete requests with the local frontend. Fail closed if it is unavailable."""
    folder = profile(base)["tokenizer"]
    if remaining() < 5:
        raise TimeoutError("deadline")
    data = json.dumps(requests, ensure_ascii=False).encode("utf-8")
    if len(data) > 32*1024*1024:
        raise Capacity("tokenizer input too large")
    proc = subprocess.run([str(SP), "-I", "-B", str(Path(__file__).with_name("token_count.py")),
                           str(STRATA), folder], input=data, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
                          timeout=min(150, remaining()), cwd=STRATA)
    if proc.returncode:
        raise ValueError("tokenizer failed: " + proc.stderr.decode("utf-8", "replace")[-400:])
    counts = json.loads(proc.stdout.decode("utf-8").strip().splitlines()[-1])
    if len(counts) != len(requests) or any(type(n) is not int or n < 1 for n in counts):
        raise ValueError("bad tokenizer response")
    return counts


def timeout_seconds(prompt, mode, output):
    rate = 550 if "1m" in mode or prompt > SAFE_512 else 1100 if "512k" in mode or prompt > SAFE_128 else 1400
    return max(600, min(2400, int(180 + prompt/rate + max(256, output)/18)))


@dataclass(frozen=True)
class Decision:
    mode: str
    prompt: int
    output: int
    total: int
    capacity: int
    reuse: bool
    timeout_s: int

    def json(self):
        return asdict(self)


def decide(prompt, output, requested=None, *, task="daily", effort="low", sm=120, active=None,
           active_capacity=0):
    if type(prompt) is not int or prompt < 1 or type(output) is not int or output < 1:
        raise ValueError("positive integer input and output budgets required")
    total = prompt + output
    raw = (requested or "auto").strip().lower() or "auto"
    if raw == "auto":
        if total > SAFE_512:
            target = "5_ctx_1m"
        elif total > SAFE_128:
            target = "5b_ctx_512k"
        else:
            target = original().recommend_mode(task=task, context_tokens=total,
                                               prefer_iq=effort in ("high", "xhigh"))["mode"]
        if sm != 120:
            target = {"2_std_basalt": "6_human_q4", "4_ext_basalt": "3_ext_strata"}.get(target, target)
    else:
        target = original().resolve_mode_name(ALIASES.get(raw, raw), REG)
    if target not in CAPS:
        raise ValueError(f"unavailable mode {target}")
    if "basalt" in target and sm != 120:
        raise ValueError("explicit Basalt requires sm_120")
    if total > CAPS[target]:
        raise Capacity(f"input {prompt} + output {output} exceeds {target} capacity {CAPS[target]}")
    return Decision(target, prompt, output, total, CAPS[target], active == target and active_capacity >= total,
                    timeout_seconds(prompt, target, output))
