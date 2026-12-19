"""One-shot client. No API key is placed in the command line or console history."""
import argparse
import base64
import io
import json
import sys
from pathlib import Path

from access import api


def read_arg(s):
    return sys.stdin.read() if s=="-" else s


def picture(file):
    # Only the foreground client may open an explicitly named image. No paths reach the engine.
    from PIL import Image, ImageOps
    with Image.open(file,formats=("PNG","JPEG")) as img:
        if getattr(img,"n_frames",1)!=1 or img.width*img.height>32000000:
            raise ValueError("choose a single PNG or JPEG, up to 32 megapixels")
        buf=io.BytesIO()
        img.thumbnail((1280,1024))
        im=ImageOps.exif_transpose(img).convert("RGB")
        im.save(buf,format="PNG")
    return "data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode("ascii")


def user(text,file=None):
    if not file:
        return dict(role="user",content=text)
    return dict(role="user",content=[dict(type="image_url",image_url=dict(url=picture(file))),dict(type="text",text=text)])


def factory():
    p=argparse.ArgumentParser(description="Qwen4 local client")
    commands=p.add_subparsers(dest="command",required=True)
    notes=commands.add_parser("note",help="local notes only, no server or model")
    notes.add_argument("verb", choices=("get","titles","put","forget"))
    notes.add_argument("name",nargs="?")
    notes.add_argument("--scope",required=True,choices=("shared","xiaoqian"))
    notes.add_argument("--alias",action="append",default=[])
    notes.add_argument("--confirm",action="store_true",help="confirm change, put reads the value from stdin")
    for name in ("status","models","unload","stop"):
        commands.add_parser(name)
    for name in ("chat","plan","wake","tick","analyze","agent"):
        q=commands.add_parser(name)
        if name=="tick":
            q.add_argument("prompt",nargs="?")
        else:
            q.add_argument("prompt",help="question or a dash to read standard input")
        if name in ("wake","tick"):
            q.add_argument("--busy",action="store_true")
        else:
            q.add_argument("--mode",default="auto",help="auto, 1–6 or a full mode identifier")
        if name in ("chat","plan","wake","tick"):
            q.add_argument("--image",type=Path)
            q.add_argument("--history",type=Path,help="UTF-8 JSON array of past messages")
        if name in ("chat","wake"):
            q.add_argument("--note",help="reference ONE named shared note, plain text only")
        if name in ("chat","plan","analyze"):
            q.add_argument("--context-window",type=int,choices=(131072,524288))
        if name in ("chat","plan"):
            q.add_argument("--system")
            q.add_argument("--task",default="daily")
        if name in ("analyze","agent"):
            q.add_argument("--file",dest="files",action="append",required=name=="analyze",default=[])
        if name=="agent":
            q.add_argument("--query",action="append",default=[])
        q.add_argument("--effort",choices=("off","low","high","xhigh"))
        q.add_argument("--max",type=int)
        q.add_argument("--json",action="store_true")
    s=commands.add_parser("study",help="read UTF-8 text first, then answer about the text and one image using mode 5")
    s.add_argument("document",type=Path)
    s.add_argument("question")
    s.add_argument("--image",type=Path,required=True)
    s.add_argument("--max",type=int,default=1536)
    s.add_argument("--json",action="store_true")
    doc=commands.add_parser("ask-doc",help="private mode 6, one document and independent questions, closes on exit")
    doc.add_argument("document",help="UTF-8 .txt/.md path, or a single inbox filename with --office")
    doc.add_argument("questions",nargs="+",help="one argument per question")
    doc.add_argument("--office",action="store_true",help="read only the named office/inbox file")
    doc.add_argument("--effort",choices=("off","low","high","xhigh"),default="low")
    doc.add_argument("--max",type=int,default=512)
    doc.add_argument("--no-pin",action="store_true",help="disable the shared prefix checkpoint")
    doc.add_argument("--json",action="store_true")
    s=commands.add_parser("search")
    s.add_argument("query")
    s.add_argument("--provider",choices=("web","github","enwiki","zhwiki"),default="web")
    s.add_argument("--limit",type=int,default=5)
    commands.add_parser("read").add_argument("name")
    word=commands.add_parser("word")
    word.add_argument("name")
    word.add_argument("text",help="text or a dash to read standard input")
    word.add_argument("--title",default="")
    sheet=commands.add_parser("excel")
    sheet.add_argument("name")
    sheet.add_argument("rows",help="JSON array of rows or a dash to read standard input")
    return p


def send(a):
    action=a.command
    if action=="ask-doc":
        from document_batch import answer,extract
        result=answer(extract(a.document,a.office),a.questions,limit=a.max,effort=a.effort,cache=not a.no_pin)
        if a.json:
            return result
        lines=[]
        for i,r in enumerate(result["answers"],1):
            suffix="（已達輸出上限）" if r["finish"]=="length" else ""
            lines.append(f"{i}. {r['answer']}{suffix}")
        return "\n\n".join(lines)
    if action=="note":
        from companion_memory import Notes
        notes=Notes(a.scope)
        if a.verb=="titles":
            return [{"title":x["title"],"rev":x["rev"]} for x in notes.entries()]
        if not a.name:
            raise ValueError("請指定筆記標題。")
        if a.verb=="get":
            hit=notes.lookup(a.name)
            return hit["value"] if hit else "未知"
        if not a.confirm:
            raise ValueError("修改筆記需要 --confirm。新增或更正請從標準輸入提供值。")
        expected=notes.revision(a.name)
        value=read_arg("-").rstrip("\r\n") if a.verb=="put" else None
        rev=notes.edit(a.name,value,aliases=a.alias,confirmed=True,revision=expected)
        return {"scope":a.scope,"rev":rev,"action":a.verb}
    if action in ("status","models"):
        return api("/health" if action=="status" else "/v1/models",timeout=4)
    if action in ("unload","stop"):
        return api("/v1/unload" if action=="unload" else "/v1/shutdown",{},timeout=40)
    if action=="search":
        return api("/tools/search",dict(query=a.query,limit=a.limit,provider=a.provider),timeout=30)
    if action=="read":
        return api("/tools/read",dict(name=a.name),timeout=45)["text"]
    if action=="word":
        return api("/tools/export",dict(name=a.name,title=a.title,text=read_arg(a.text)),timeout=45)
    if action=="excel":
        return api("/tools/export",dict(name=a.name,rows=json.loads(read_arg(a.rows))),timeout=45)
    if action=="study":
        if (a.document.suffix.lower() not in (".txt",".md") or not a.document.is_file()
                or a.document.stat().st_size>12*1024*1024):
            raise ValueError("provide a UTF-8 .txt or .md file up to 12 MiB")
        data=dict(document=a.document.read_text(encoding="utf-8-sig"),question=a.question,
                  image_url=picture(a.image),max_tokens=a.max)
        r=api("/v1/document-image",data,timeout=5200)
        return render(r,a.json)
    data={}
    if getattr(a,"context_window",None) is not None:
        data["context_window"]=a.context_window
    if a.effort:
        data["reasoning_effort"]=a.effort
    if a.max is not None:
        data["max_tokens"]=a.max
    if hasattr(a,"mode"):
        data["mode"]=a.mode
    note=getattr(a,"note",None)
    if note is not None and (a.image or a.history or getattr(a,"system",None)
                            or getattr(a,"busy",False) or getattr(a,"task","daily")!="daily"):
        raise ValueError("只支援單次純文字提問引用筆記。")
    text=read_arg(a.prompt)
    if action=="agent":
        data["instruction"]=text
        data["options"]=[dict(kind="read",name=name) for name in a.files]+[dict(kind="search",query=q) for q in a.query]
        r=api("/v1/agent",data,timeout=5000)
    else:
        messages=[]
        if getattr(a,"system",None):
            messages.append(dict(role="system",content=a.system))
        if getattr(a,"history",None):
            past=json.loads(a.history.read_text(encoding="utf-8-sig"))
            if not isinstance(past,list):
                raise ValueError("history expects an array")
            messages+=past
        if text or getattr(a,"image",None):
            messages.append(user(text or "請簡短描述畫面。",getattr(a,"image",None)))
        if messages:
            data["messages"]=messages
        if note is not None:
            from companion_memory import reference
            data=reference(data,"shared",note)
        if action in ("wake","tick"):
            if action=="wake" and not a.image and not a.history and note is None:
                data.pop("messages",None)
                data["utterance"]=text
            data["foreground_busy"]=a.busy
            r=api("/v1/"+action,data)
            return r if a.json else r["reply"]
        if action=="analyze":
            data["files"]=a.files
            r=api("/tools/analyze",data,timeout=2600)
        else:
            data["task"]=a.task
            if action=="plan":
                return api("/v1/plan",data,timeout=180)
            r=api("/v1/chat/completions",data,timeout=2700)
    return render(r,a.json)


def render(r,as_json):
    if as_json:
        return r
    choice=r["choices"][0]
    if choice.get("finish_reason")=="length":
        print("Reached output limit. Use --max to reserve a larger answer.",file=sys.stderr)
    return choice["message"]["content"]


def main():
    try:
        r=send(factory().parse_args())
        print(r if isinstance(r,str) else json.dumps(r,ensure_ascii=False,indent=2))
    except (RuntimeError,ValueError,OSError) as exc:
        print(str(exc),file=sys.stderr)
        return 1
    return 0


if __name__=="__main__":
    raise SystemExit(main())
