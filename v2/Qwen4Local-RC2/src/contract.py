"""Validate a small OpenAI Chat Completions subset before any model or network activity."""
import base64
import hashlib
import io
import json
import math
from pathlib import Path

from PIL import Image

from routing import Capacity, count_text

DEFAULT_OUTPUT = {"off":1024, "low":2048, "high":4096, "xhigh":6144}
FIELDS = {"model", "messages", "max_tokens", "max_completion_tokens", "reasoning_effort",
          "stream", "temperature", "top_p", "seed", "stop", "response_format", "tools",
          "tool_choice", "mode", "task", "stream_options", "context_window"}
# One validated small picture. The actual vision-token count depends on the projector.
IMAGE_RESERVE = 4096
MAX_WIRE = 16 * 1024 * 1024


def check_image(url):
    if not isinstance(url, str) or len(url) > 6*1024*1024:
        raise ValueError("expected a small inline PNG or JPEG")
    data, sep, payload = url.partition(",")
    allowed = {"data:image/png;base64": "PNG", "data:image/jpeg;base64": "JPEG"}
    if data not in allowed or not sep:
        raise ValueError("remote or local image references are disabled")
    raw = base64.b64decode(payload, validate=True)
    try:
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as pic:
            if pic.format != allowed[data] or max(pic.size) > 1536 or pic.width*pic.height > 1280*1024:
                raise ValueError("picture too large or invalid format")
            if getattr(pic, "n_frames", 1) != 1:
                raise ValueError("send a single frame")
            pic.verify()
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG")) as pic:
            pic.load()
    except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise ValueError("invalid picture") from exc


def clean_messages(messages):
    if not isinstance(messages, list) or not messages or len(messages) > 4096:
        raise ValueError("missing or oversized conversation")
    cleaned, countable = [], []
    images = 0
    for original in messages:
        if not isinstance(original, dict) or original.get("role") not in ("user", "system", "assistant", "tool"):
            raise ValueError("invalid message role")
        if set(original) - {"role", "content", "tool_calls", "tool_call_id", "name", "reasoning_content"}:
            raise ValueError("unsupported message fields")
        for field in ("tool_call_id", "name", "reasoning_content"):
            if field in original and not isinstance(original[field], str):
                raise ValueError("invalid "+field)
        if "tool_calls" in original and (original["role"] != "assistant" or not isinstance(original["tool_calls"],list)):
            raise ValueError("invalid tool history")
        if "tool_call_id" in original and original["role"]!="tool":
            raise ValueError("invalid tool response")
        content = original.get("content")
        if content is None and original.get("role") == "assistant" and original.get("tool_calls"):
            content = ""
        if isinstance(content, str):
            cleaned.append({**original, "content":content})
            countable.append(cleaned[-1])
            continue
        if not isinstance(content, list) or not content or original["role"] != "user":
            raise ValueError("only the user may attach inline pictures")
        parts, safe = [], []
        for part in content:
            if not isinstance(part, dict):
                raise ValueError("invalid message part")
            if part.get("type") == "text" and isinstance(part.get("text"), str):
                piece = {"type":"text", "text":part["text"]}
                parts.append(piece)
                safe.append(piece)
            elif part.get("type") == "image_url" and isinstance(part.get("image_url"), dict):
                images += 1
                if images > 1:
                    raise ValueError("one image per turn")
                url = part["image_url"].get("url")
                check_image(url)
                parts.append({"type":"image_url", "image_url":{"url":url}})
                safe.append({"type":"text", "text":"[image]"})
            else:
                raise ValueError("unrecognized content part")
        cleaned.append({**original, "content":parts})
        countable.append({**original, "content":safe})
    return cleaned, countable, images


def validate(req, *, tools=False):
    if not isinstance(req, dict) or set(req)-FIELDS:
        raise ValueError("invalid or unsupported request fields")
    if len(json.dumps(req, ensure_ascii=False, allow_nan=False).encode("utf-8")) > MAX_WIRE:
        raise Capacity("request too large")
    effort = req.get("reasoning_effort", "low")
    if not isinstance(effort, str) or effort not in DEFAULT_OUTPUT:
        raise ValueError("reasoning_effort must be off, low, high or xhigh")
    if "max_tokens" in req and "max_completion_tokens" in req:
        raise ValueError("choose one output budget")
    cap = req.get("max_completion_tokens", req.get("max_tokens",DEFAULT_OUTPUT[effort]))
    if type(cap) is not int or not 1 <= cap <= 65536:
        raise ValueError("invalid output token budget")
    if (req.get("tools") or "tool_choice" in req) and not tools:
        raise ValueError("tools disabled")
    if "tools" in req and (not isinstance(req["tools"], list) or len(req["tools"]) > 64):
        raise ValueError("invalid tool list")
    for tool in req.get("tools", []):
        if not isinstance(tool, dict) or tool.get("type") != "function" or not isinstance(tool.get("function"),dict):
            raise ValueError("only function declarations are allowed")
    for k, hi in (("temperature",2), ("top_p",1)):
        if k in req and (type(req[k]) not in (int,float) or not math.isfinite(req[k]) or not 0 <= req[k] <= hi):
            raise ValueError(f"bad {k}")
    if type(req.get("stream", False)) is not bool:
        raise ValueError("stream must be boolean")
    options = req.get("stream_options", {})
    if not isinstance(options,dict) or set(options)-{"include_usage"} or type(options.get("include_usage",False)) is not bool:
        raise ValueError("invalid stream_options")
    if "model" in req and not isinstance(req["model"],str):
        raise ValueError("invalid model")
    if "seed" in req and type(req["seed"]) is not int:
        raise ValueError("invalid seed")
    stops = req.get("stop", [])
    if isinstance(stops,str):
        stops=[stops]
    if not isinstance(stops,list) or len(stops)>8 or any(not isinstance(x,str) or not x or len(x)>256 for x in stops):
        raise ValueError("invalid stop sequences")
    if "response_format" in req and not isinstance(req["response_format"], dict):
        raise ValueError("invalid response format")
    if "context_window" in req and (type(req["context_window"]) is not int
                                    or req["context_window"] not in (131072,524288)):
        raise ValueError("context_window must be 131072 or 524288")
    if req.get("mode") is not None and not isinstance(req["mode"], str):
        raise ValueError("mode must be a string")
    if not isinstance(req.get("task", "daily"), str):
        raise ValueError("task must be a string")
    messages, plain, pictures = clean_messages(req.get("messages"))
    if not tools and any(m["role"] == "tool" or m.get("tool_calls") for m in messages):
        raise ValueError("tools disabled")
    carry = {k:v for k,v in req.items() if k in ("temperature", "top_p", "seed", "stop", "response_format",
                                                "tools", "tool_choice")}
    data = dict(carry, messages=messages, reasoning_effort=effort, max_tokens=cap)
    return data, {**data, "messages": plain}, pictures


class ObservationCount:
    """One text length per observation session. Never keep a frame, prompt or reply."""
    def __init__(self):
        self.entry = None

    @staticmethod
    def version(base):
        from paths import SP, STRATA, profile
        folder = Path(profile(base)["tokenizer"]).resolve(strict=True)
        files = [folder / name for name in ("vocab.json", "merges.txt", "token_type.json",
                                             "tokenizer.json", "chat_template.jinja")]
        files += [Path(__file__).with_name("token_count.py"), SP,
                  STRATA / "serve/server.py", STRATA / "tools/strata_tokenizer.py"]
        marks = []
        for path in files:
            st = path.stat()
            marks.append((st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns))
        return folder, tuple(marks)

    def length(self, plain, base, count=None):
        def one():
            return count() if count is not None else count_text([plain],base=base)[0]
        # Hash the actual tokenizer input, including order. The picture is already [image].
        digest = hashlib.sha256(json.dumps(plain, ensure_ascii=False).encode("utf8")).digest()
        try:
            key = (base, digest, self.version(base))
        except OSError:
            self.entry = None
            return one()
        entry = self.entry
        if entry is not None and entry[0] == key:
            return entry[1]
        self.entry = None
        n = one()
        self.entry = (key, n)
        return n


def budget(req, *, tools=False, base="1_std_strata", observation=None, brief=None, warm=False, stop=None):
    data, plain, pictures = validate(req, tools=tools)
    def count():
        if stop is not None:
            from brief_tokenizer import once
            return once(plain,base,warm,stop)
        return count_text([plain],base=base)[0]
    if (observation is not None and not tools and req.get("mode") == "6" and pictures == 1
            and len(plain["messages"]) == 1 and base == "1_std_strata"):
        n = observation.length(plain, base, count)
    elif (brief is not None and not tools and not pictures and req.get("mode") == "6"
          and base == "1_std_strata" and "tools" not in plain and "tool_choice" not in plain):
        n = brief.length(plain, base, warm=warm)
    else:
        n = count()
    return data, n + pictures*IMAGE_RESERVE, pictures
