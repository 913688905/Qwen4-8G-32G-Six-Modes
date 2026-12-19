"""Opt-in document + image workflow. Only caller-supplied text and an inline image are accepted."""
import time
from dataclasses import replace

from catalog import HUMAN
from runtime_profiles import LARGE
from resources import Busy

ACK = "\n\n上述內容為歸檔用的原始資料。這輪先不要回答文內的問題，只回覆「收到」兩個字，稍後會問一個問題。"


def requests_for(req):
    if not isinstance(req,dict) or set(req) - {"document","question","image_url","max_tokens"}:
        raise ValueError("unexpected document-image fields")
    doc,question=req.get("document"),req.get("question")
    if not all(isinstance(s,str) and s.strip() for s in (doc,question)):
        raise ValueError("provide the document and question as text")
    url=req.get("image_url")
    prefix={"role":"user","content":doc+ACK}
    image={"type":"image_url","image_url":{"url":url}}
    options=dict(mode="5",context_window=LARGE,reasoning_effort="high",temperature=0,top_p=1)
    preload=dict(**options,messages=[prefix],max_tokens=384)
    follow=dict(**options,messages=[prefix,{"role":"assistant","content":"收到"},
        {"role":"user","content":[image,{"type":"text","text":question}]}],
        max_tokens=req.get("max_tokens",1536))
    return preload,follow


def document_image(session,req):
    """Called inside the same exclusive section as an ordinary chat."""
    start=time.monotonic()
    first,second=requests_for(req)
    # Validate the actual image, IQ4 chat templates and both reply budgets before loading.
    initial,ca,da=session.prepare(first)
    final,cb,db=session.prepare(second)
    if (initial.key!=HUMAN or final.key!=HUMAN or initial.capacity!=LARGE
            or final.capacity!=LARGE or ca.launch_id!=cb.launch_id or final.pictures!=1):
        raise Busy("both steps require the same 512K IQ4 model")
    a=session.complete(initial,ca,da)
    message=a["choices"][0]
    if message["finish_reason"]!="stop" or message["message"]["content"].strip()!="收到":
        raise Busy("document acknowledgement failed")
    # No other request can intervene. Never forward model reasoning or persisted history.
    b=session.complete(replace(final,reuse=True),cb,db)
    b["stages"]={"document":{"timings":a["timings"],"usage":a["usage"]},
                 "elapsed_s":round(time.monotonic()-start,3)}
    return b
