"""Authenticated loopback-only API. Start idle, return one request per connection."""
import argparse
import hmac
import json
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

from access import GATEWAY_PORT, secret
from capabilities import Capabilities, fields
from catalog import PUBLIC
from contract import MAX_WIRE
from local_session import LocalSession, make_id
from paths import remaining
from resources import Busy
from runtime_profiles import DedicatedBusy
from routing import Capacity


def encode(value):
    return json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode("utf-8")


def unique(items):
    result={}
    for key,value in items:
        if key in result:
            raise ValueError("duplicate parameter")
        result[key]=value
    return result


def invalid_number(token):
    raise ValueError("invalid number")


def failure(message,kind):
    return {"error":{"message":message,"type":kind,"code":kind}}


class Loopback(ThreadingHTTPServer):
    allow_reuse_address=False
    daemon_threads=False
    block_on_close=True
    timeout=.4
    request_queue_size=8

    def __init__(self,app,key,port=GATEWAY_PORT,*,handler=None):
        self.app=app
        self.key=key
        self.end=threading.Event()
        self.limit=threading.BoundedSemaphore(8)
        super().__init__(("127.0.0.1",port), Handler if handler is None else handler)

    def server_bind(self):
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        # Avoid a reverse DNS lookup of the host during launch.
        self.socket.bind(self.server_address)
        self.server_address=self.socket.getsockname()
        self.server_name,self.server_port=self.server_address

    def process_request(self,request,client_address):
        if client_address[0]!="127.0.0.1" or not self.limit.acquire(False):
            self.shutdown_request(request)
            return
        request.settimeout(12)
        try:
            super().process_request(request,client_address)
        except BaseException:
            self.limit.release()
            raise

    def process_request_thread(self,request,client_address):
        try:
            super().process_request_thread(request,client_address)
        finally:
            self.limit.release()

    def handle_error(self,request,client_address):
        # Never include request bodies, paths, partial answers or credentials in logs.
        print("client connection ended",file=sys.stderr,flush=True)

    def run(self):
        while not self.end.is_set() and remaining()>0:
            self.handle_request()


class Handler(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    server_version="Qwen4Local"
    sys_version=""
    streamed=False

    def log_message(self,*args):
        pass

    def handle_expect_100(self):
        self.send_error(417)
        return False

    def headers_out(self,code,content_type,size=None):
        self.send_response(code)
        self.send_header("Content-Type",content_type)
        if size is not None:
            self.send_header("Content-Length",str(size))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Connection","close")
        self.end_headers()

    def reply(self,code,body):
        if self.streamed:
            self.emit(body)
            self.wfile.write(b"data: [DONE]\n\n")
            return
        wire=encode(body)
        self.headers_out(code,"application/json; charset=utf-8",len(wire))
        self.wfile.write(wire)

    def emit(self,obj):
        if not self.streamed:
            self.headers_out(200,"text/event-stream; charset=utf-8")
            self.streamed=True
        self.wfile.write(b"data: "+encode(obj)+b"\n\n")
        self.wfile.flush()

    def stream_chat(self,req):
        rid=make_id()
        created=int(time.time())
        include=(req.get("stream_options") or {}).get("include_usage",False) if isinstance(
            req.get("stream_options",{}),dict) else False
        def publish(evt,route):
            choices=[]
            for choice in evt.get("choices",[]):
                delta={k:v for k,v in choice.get("delta",{}).items() if k in ("role","content","tool_calls")}
                if not delta or (not delta.get("content") and not delta.get("tool_calls") and not delta.get("role")):
                    continue
                choices.append(dict(index=choice.get("index",0),delta=delta,finish_reason=None))
            if choices:
                self.emit(dict(id=rid,object="chat.completion.chunk",created=created,
                               model="qwen4-mode-"+route.mode,choices=choices))
        result=self.server.app.session.chat(req,callback=publish,request_id=rid)
        base=dict(id=rid,object="chat.completion.chunk",created=created,model=result["model"])
        self.emit(dict(**base,choices=[dict(index=0,delta={},finish_reason=result["choices"][0]["finish_reason"])]))
        if include:
            self.emit(dict(**base,choices=[],usage=result["usage"],route=result["route"]))
        self.wfile.write(b"data: [DONE]\n\n")

    def authorize(self):
        h=self.headers
        if (h.get_all("Host")!=[f"127.0.0.1:{self.server.server_port}"] or h.get("Origin") is not None or
                "Transfer-Encoding" in h or "Content-Encoding" in h):
            return False
        auth=h.get_all("Authorization") or []
        return len(auth)==1 and hmac.compare_digest(auth[0].encode("latin1"),("Bearer "+self.server.key).encode())

    def read_body(self, maximum=MAX_WIRE):
        lengths=self.headers.get_all("Content-Length")
        if (not lengths or len(lengths)!=1 or not lengths[0].isascii() or not lengths[0].isdecimal()
                or len(lengths[0])>9 or self.headers.get_content_type()!="application/json"):
            raise ValueError("expected JSON with one content length")
        n=int(lengths[0])
        if not 2<=n<=maximum:
            raise Capacity(f"body must be between 2 and {maximum} bytes")
        raw=self.rfile.read(n)
        if len(raw)!=n:
            raise ValueError("short request")
        data=json.loads(raw.decode("utf-8"),object_pairs_hook=unique,parse_constant=invalid_number)
        if not isinstance(data,dict):
            raise ValueError("expected JSON object")
        return data

    def handle_api(self,post):
        self.close_connection=True
        if not self.authorize():
            return self.reply(401,failure("local authorization required","unauthorized"))
        path=self.path
        app=self.server.app
        session=app.session
        if not post:
            if path=="/health":
                return self.reply(200,{**session.status(),"enabled":app.flags()})
            if path=="/v1/models":
                data=[dict(id="qwen4-"+name,object="model",created=0,owned_by="local") for name in
                      ["local",*("mode-"+k for k in PUBLIC)]]
                return self.reply(200,{"object":"list","data":data})
            return self.reply(404,failure("unknown endpoint","not_found"))
        req=self.read_body()
        with session.exclusive():
            if path=="/v1/plan":
                route,_,_=session.prepare(req)
                result=route.json()
            elif path=="/v1/document-image":
                from staged import document_image
                result=document_image(session,req)
            elif path=="/v1/chat/completions":
                if req.get("stream") is True:
                    return self.stream_chat(req)
                result=session.chat(req)
            elif path in ("/v1/tick","/v1/wake"):
                result=app.event(req,tick=path=="/v1/tick")
            elif path=="/v1/unload":
                fields(req,())
                result=session.unload()
            elif path=="/v1/shutdown":
                fields(req,())
                result=session.unload("shutdown")
                self.server.end.set()
            elif path=="/v1/agent":
                result=app.agent_read(req)
            elif path=="/tools/search":
                result=app.web(req)
            elif path=="/tools/read":
                fields(req,("name",))
                result={"name":req.get("name"),"text":app.office.read(req.get("name"))}
            elif path=="/tools/analyze":
                result=app.analyze(req)
            elif path=="/tools/export":
                fields(req,("name","title","text","rows"))
                result=app.office.export(req.get("name"),req)
            else:
                return self.reply(404,failure("unknown endpoint","not_found"))
        self.reply(200,result)

    def dispatch(self,post):
        try:
            try:
                self.handle_api(post)
            except DedicatedBusy:
                self.reply(503,failure("模式④的低餘量設定已停用。下次請求會改用一般餘量。","dedicated_stopped"))
            except Busy:
                if self.path in ("/v1/wake","/v1/tick"):
                    self.reply(200,{"status":"busy","reply":"在忙"})
                else:
                    self.reply(503,failure("在忙","busy"))
            except Capacity as exc:
                self.reply(413,failure(str(exc),"context_length_exceeded"))
            except PermissionError:
                self.reply(403,failure("capability disabled or access denied","permission_denied"))
            except FileExistsError:
                self.reply(409,failure("output already exists","conflict"))
            except FileNotFoundError:
                self.reply(404,failure("a required local file is missing","not_found"))
            except (TimeoutError,requests.Timeout):
                self.reply(504,failure("request timed out","timeout"))
            except (ValueError,TypeError,KeyError,RecursionError,OverflowError):
                self.reply(400,failure("check request fields, mode and input format","invalid_request"))
            except Exception as exc:
                print("operation failed",type(exc).__name__,file=sys.stderr,flush=True)
                self.reply(502,failure("local operation failed","backend_error"))
        except (OSError,TimeoutError):
            pass

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for flag in ("office","agent","network","companion"):
        p.add_argument("--"+flag,action="store_true")
    p.add_argument("--dedicated-text",action="store_true",help="opt into narrow-headroom text on mode 4")
    p.add_argument("--portable-fast",action="store_true",help="use 6 workers in portable 4K and 8K sessions")
    p.add_argument("--portable-idle",type=int,default=30)
    p.add_argument("--idle",type=int,default=240)
    args=p.parse_args()
    s=LocalSession(idle=args.idle,portable_idle=args.portable_idle,agent=args.agent,
                   dedicated_text=args.dedicated_text,portable_fast=args.portable_fast)
    try:
        app=Capabilities(s,office=args.office,network=args.network,companion=args.companion)
        with Loopback(app,secret(create=True)) as server:
            print("Qwen4Local",server.server_address,"idle",app.flags(),flush=True)
            server.run()
    except KeyboardInterrupt:
        pass
    finally:
        s.close()


if __name__=="__main__":
    main()
