"""Local-only, first-use adapter. The model, its threads and the history belong to one shell."""
import base64
import math
import queue
import re
import threading
import time


def connect():
    from xiaoqian_backend import settings, check_install
    cfg = settings(create=True)
    check_install(cfg)
    from xiaoqian_pet_api import LocalSession, PetAPI
    session = LocalSession(private_vision=True,xiaoqian=True,agent=False,
                           portable_idle=cfg["idle_seconds"],observation_cache=True,companion_gpu=False)
    try:
        # Private, in-process adapter only. The independent HTTP server retains
        # its own allow_images setting. Only explicit UI requests supply consent.
        persona=cfg["persona"]+"使用者可以更換你的桌寵形象。依本次畫面和視窗核對結果回答，不要猜現在的外觀或位置。"
        return PetAPI(session,dict(cfg,persona=persona,allow_search=False,allow_images=True),cloud=None)
    except Exception:
        session.close()
        raise


def view_question(prompt):
    """Require a command, not a mention of the desktop in ordinary chat."""
    match=re.fullmatch(r"(?:小千[，, ]*)?(?:請|请|幫我|帮我)?看(?:看|一下)?(?:我的)?"
                       r"(?:桌面|螢幕|屏幕|畫面|画面)(?:[。！？!?]|[，,：: ]+(.*))?",prompt.strip())
    if not match:
        return None
    return (match[1] or "").strip() or "用繁體中文簡短說說螢幕上正在做什麼。"


class Screen:
    """One outstanding observation per shell. Never retain captured image data."""
    def __init__(self):
        self.next_at=0.
        self.avatar=None
        self.identity=""

    def describe(self,before,region,image):
        from xq_identity import guidance, identify
        self.identity=identify(before if before is self.avatar else None,region,image)
        return guidance(self.identity)+"\n"

    def history_prompt(self,prompt):
        identity=self.identity
        self.identity=""
        return prompt+("\n【只指當時那張截圖】"+identity if identity else "")

    def remaining(self):
        return min(60,max(0,math.ceil(self.next_at-time.monotonic())))

    def observed(self):
        self.next_at=time.monotonic()+60

    def read(self,app,selected,question,speak=False,*,check=None):
        """Caller holds the session lock. Never retry or fall back to text."""
        import xq_frame as frame
        from owned_engine import clear_for_launch
        from policy import desktop_preflight
        from portable_limits import VIEW_RAM_GIB, VRAM_MIB
        from resources import require
        target,region,start_by=selected
        session=app.session
        def valid():
            return not session.stop.is_set() and frame.scope(target)==region
        if self.remaining() or time.monotonic()>=start_by or not valid():
            return None
        app.companion_ready(tick=True)
        if check:
            check()
        else:
            warm=bool(session.active)
            if not warm:
                clear_for_launch()
            stats=desktop_preflight(warm=warm,image=True)
            if not warm:
                require(stats,VIEW_RAM_GIB,VRAM_MIB,max_temp=79)
        # A stale request cannot start a capture. Once admitted the child gets
        # its own bounded four seconds, independent of cold preflight duration.
        if not valid() or time.monotonic()>=start_by:
            return None
        before=self.avatar
        image=frame.capture(target,region,session.stop)
        if not image or not valid():
            return None
        hint=self.describe(before,region,image)
        body=dict(image="data:image/jpeg;base64,"+base64.b64encode(image).decode("ascii"),
                  question=question,max_tokens=96,consent=True,speak=speak)
        if check:
            check()
        if not valid():
            return None
        self.observed()
        return app.native(body,tick=True,local_identity=hint)


def request(app, prompt, history, speech, *, view=None):
    body = dict(utterance=prompt,history=history[-6:],max_tokens=192,
                speak=bool(speech and app.config["voice_text"]))
    with app.session.exclusive():
        if view is None:
            result = app.native(body,tick=False)
        else:
            screen,selected,question=view
            result=screen.read(app,selected,question,body["speak"])
            if result is None:
                return "error","沒取得畫面。請保持聊天窗在前景、滑鼠留在同一螢幕，再試一次。",None,""
    if result.get("status") != "ok":
        return "busy","在忙，稍後再試。",None,""
    reply = result["reply"].strip()
    if not reply:
        return "error","沒有收到文字回覆。",None,""
    done = result.get("finish_reason") == "stop"
    audio = result.get("tts_text") if done and body["speak"] else None
    return "ok" if done else "partial",reply,audio,result.get("voice_locale","zh-TW")


class Dialog:
    def __init__(self, factory=connect):
        self.factory = factory
        self.screen = Screen()
        self.history = []
        self.view_screen = None
        self.pending = self.worker = self.app = None
        self.stop = threading.Event()
        self.responses = queue.SimpleQueue()

    def send(self, question, speak, *, view=None):
        if self.pending or self.stop.is_set():
            return False
        q = question.strip()
        if not q or len(q)>1000:
            return False
        self.pending = q
        self.view_screen = view[0] if view else None
        self.worker = threading.Thread(target=self._answer,args=(q,speak,view),name="xq-chat")
        self.worker.start()
        return True

    def _answer(self, question, speak, view):
        try:
            if self.app is None:
                self.app = self.factory()
            if self.stop.is_set():
                return
            result = request(self.app,question,list(self.history),speak,view=view)
        except Exception as exc:
            if any(t.__name__=="Busy" for t in type(exc).__mro__):
                result = "busy","在忙，請稍後再試。",None,""
            elif view is not None:
                result = "error","這次未能讀圖，請確認本機視覺設定後再試。",None,""
            elif type(exc).__name__ in ("Capacity","ValueError"):
                result = "error","請縮短訊息或清除這段對話。",None,""
            else:
                result = "error","無法使用本機模型，請檢查小千後端設定。",None,""
        if not self.stop.is_set():
            self.responses.put(result)

    def receive(self):
        try:
            result = self.responses.get_nowait()
        except queue.Empty:
            return None
        prompt=self.view_screen.history_prompt(self.pending) if self.view_screen else self.pending
        self.view_screen=None
        if result[0]=="ok" and not self.stop.is_set():
            self.history = self.history[-4:] + [dict(role="user",content=prompt),
                                              dict(role="assistant",content=result[1][:4096])]
        self.pending = None
        return result

    def close(self):
        self.stop.set()
        if self.app:
            self.app.session.stop.set()
        if self.worker:
            self.worker.join()
        if self.app:
            self.app.session.close()
            self.app = None
        self.history.clear()
        self.screen.identity=""
        self.screen.avatar=self.view_screen=None
