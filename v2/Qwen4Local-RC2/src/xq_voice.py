"""Small synchronous TTS provider contract. Called on a dedicated worker, never on Tk."""
import json
from pathlib import Path
import tempfile
import threading
import time

PREFS = Path(__file__).resolve().parents[1]/"runtime"/"xiaoqian-speaker.json"


def load(path=PREFS):
    try:
        if path.resolve()!=path or path.stat().st_size>4096:
            return "",65
        prefs=json.loads(path.read_text(encoding="utf-8"))
        token,value=prefs["voice"],prefs["volume"]
        if isinstance(token,str) and len(token)<=1024 and type(value) is int and 0<=value<=100:
            return token,value
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        pass
    return "",65


def save(token,value,path=PREFS):
    if (path.resolve()!=path or not isinstance(token,str) or len(token)>1024
            or type(value) is not int or not 0<=value<=100):
        raise ValueError("voice preferences")
    path.parent.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile("w",encoding="utf8",dir=path.parent,delete=False) as out:
        tmp=Path(out.name)
        json.dump(dict(voice=token,volume=value),out,ensure_ascii=False)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def voices():
    """Only immutable strings cross COM apartments."""
    import pythoncom
    from win32com.client import Dispatch
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    tokens=None
    try:
        tokens=Dispatch("SAPI.SpVoice").GetVoices()
        return [(tokens.Item(i).Id,tokens.Item(i).GetDescription()) for i in range(tokens.Count)]
    finally:
        tokens=None
        pythoncom.CoUninitialize()


def sapi(text, locale, cancel, mouth, *, voice_id="", volume=lambda:65, _factory=None):
    """Speak literal text through the local Windows SAPI default voice."""
    import pythoncom
    from win32com.client import Dispatch
    pythoncom.CoInitializeEx(pythoncom.COINIT_APARTMENTTHREADED)
    voice = tokens = choice = None
    try:
        voice = (_factory or Dispatch)("SAPI.SpVoice")
        if voice_id:
            tokens=voice.GetVoices()
            for i in range(tokens.Count):
                choice=tokens.Item(i)
                if choice.Id==voice_id:
                    voice.Voice=choice
                    break
            else:
                raise LookupError("selected voice unavailable")
        current=volume()
        voice.Volume=current
        if cancel.is_set() or current==0:
            return
        # SVSFlagsAsync | SVSFIsNotXML. No SSML, filenames or shell interpolation.
        voice.Speak(text, 1 | 16)
        mouth(1.)
        deadline = time.monotonic() + 120
        while not voice.WaitUntilDone(55):
            pythoncom.PumpWaitingMessages()
            if cancel.is_set() or time.monotonic() >= deadline:
                voice.Speak("", 1 | 2 | 16)
                return
            value=volume()
            if value!=current:
                current=value
                voice.Volume=value
                mouth(1. if value else 0.)
    finally:
        voice = tokens = choice = None
        pythoncom.CoUninitialize()


class Voice:
    def __init__(self, provider=sapi, *, catalog=voices, prefs=PREFS):
        self.provider = provider
        self.catalog = catalog
        self.prefs=prefs
        self.voice_id,self.volume=load(prefs) if prefs else ("",65)
        self.cancel = threading.Event()
        self.worker = None
        self.level = 0
        self.failed = False
        self.lock = threading.Lock()

    def stop(self):
        with self.lock:
            self.cancel.set()
            self.level = 0

    def play(self, text, locale):
        self.stop()
        if self.provider is None or not isinstance(text,str) or not text.strip() or "\0" in text or self.volume==0:
            return False
        old = self.worker
        selected = self.voice_id
        token = threading.Event()
        self.cancel = token
        self.failed = False

        def mouth(value):
            with self.lock:
                if not token.is_set() and token is self.cancel:
                    self.level = int(100 * max(0.,min(1.,float(value))))

        def speak():
            try:
                if old and old.is_alive():
                    old.join(.45)
                    if old.is_alive():
                        raise RuntimeError("previous voice is busy")
                if not token.is_set():
                    self.provider(text[:1200],locale,token,mouth,voice_id=selected,volume=lambda:self.volume)
            except Exception:
                if not token.is_set():
                    self.failed = True
            finally:
                mouth(0)

        self.worker = threading.Thread(target=speak,daemon=True,name="xq-voice")
        self.worker.start()
        return True

    def close(self):
        self.stop()
        if self.worker:
            self.worker.join(.5)
