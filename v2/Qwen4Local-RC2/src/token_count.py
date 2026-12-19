"""Run under the installed Strata Python. Use its actual Qwen4 template without loading a model."""
import json
import os
import sys
from pathlib import Path

root = Path(sys.argv[1])
folder = Path(sys.argv[2])
pipe = sys.argv[3:] == ["--pipe"]
if pipe:
    # Keep protocol bytes separate from diagnostics, including during imports.
    wire = os.fdopen(os.dup(sys.stdout.fileno()), "wb", buffering=0)
    with open(os.devnull, "wb") as sink:
        os.dup2(sink.fileno(), sys.stdout.fileno())
sys.path.insert(0, str(root))
from serve import server as server
import strata_tokenizer as st


def service():
    def read(name):
        return json.loads((folder / name).read_text(encoding="utf-8"))

    vocab = read("vocab.json")
    tokens = [None]*len(vocab)
    for t, i in vocab.items():
        tokens[i] = t
    meta = read("tokenizer.json")
    tok = st.Tokenizer(tokens, (folder/"merges.txt").read_text(encoding="utf-8").split("\n"),
                       read("token_type.json"), meta.get("pre") or "qwen35", meta.get("special_ids") or None,
                       normalizer=meta.get("normalizer"))
    obj = server.Service(server.MockEngine(tok, [""]), tok, server.ChatTemplate(folder/"chat_template.jinja"))
    obj.set_family("qwen4")
    obj.config_effort = "low"
    return obj


def count(svc, req):
    req = svc.with_shared(req, "openai")
    messages, tools, kw = server.openai_to_messages(req)
    server.require_messages(messages)
    if server.tool_choice_of(req.get("tool_choice"))[0] == "none":
        tools = None
    force = svc.force_text(server.forced_call(req.get("tool_choice"), tools))
    messages, _ = server.prepare_format(req.get("response_format"), messages, with_tools=bool(tools))
    if server.images_of(messages):
        raise ValueError("replace validated pictures with a separate projection allowance first")
    n = len(svc.encode_prompt(messages, tools, kw, store=False))
    if force and not server.thinking_enabled(kw):
        n += len(svc.tok.encode(force, parse_special=True))
    return n


def serve_counts(svc):
    while line := sys.stdin.buffer.readline(65537):
        if len(line)>65536 or not line.endswith(b"\n"):
            raise ValueError("bad size")
        ident, req = json.loads(line.decode("utf8"))
        n = count(svc, req)
        wire.write(json.dumps([ident,n]).encode("ascii") + b"\n")
        del line, req


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    svc = service()
    if pipe:
        serve_counts(svc)
        raise SystemExit(0)
    inputs = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    print(json.dumps([count(svc, req) for req in inputs]))
