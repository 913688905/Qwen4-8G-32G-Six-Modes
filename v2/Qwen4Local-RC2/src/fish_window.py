"""Opt-in Windows client-area sampling. Never substitute a desktop capture."""
import ctypes
import io
import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import psutil
import win32gui
import win32process

PERIOD = 60.0


def identify(hwnd):
    if not hwnd or not win32gui.IsWindow(hwnd) or hwnd in (
            ctypes.windll.user32.GetShellWindow(), win32gui.GetDesktopWindow()):
        return None
    pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    p = psutil.Process(pid)
    name = p.name()
    if name.lower() in {"logonui.exe","lockapp.exe","credentialuibroker.exe","consent.exe"}:
        return None
    return (hwnd, pid, p.create_time(), win32gui.GetClassName(hwnd), name)


def can_read(target):
    h = target[0]
    return (win32gui.GetForegroundWindow() == h and identify(h) == target
            and win32gui.IsWindowVisible(h) and not win32gui.IsIconic(h))


def snapshot(target):
    # PrintWindow may block on a hung application. Run it only in a timed child.
    # Some windows return an empty DWM surface but can draw their own client area.
    ctypes.windll.user32.SetProcessDPIAware()
    return _client_image(target,3) or _client_image(target,1)


def _client_image(target,flags):
    from PIL import Image
    if not can_read(target):
        return b""
    h = target[0]
    _, _, w, height = win32gui.GetClientRect(h)
    if min(w,height)<120 or w*height>10_000_000 or max(w,height)>6000:
        return b""
    dc = win32gui.GetDC(h)
    if not dc:
        return b""
    buf=bitmap=old=None
    try:
        buf=win32gui.CreateCompatibleDC(dc)
        bitmap=win32gui.CreateCompatibleBitmap(dc,w,height)
        old=win32gui.SelectObject(buf,bitmap)
        view=ctypes.c_void_p(buf)
        gdi=ctypes.windll.gdi32
        if not gdi.PatBlt(view,0,0,w,height,0x42):
            return b""
        if not ctypes.windll.user32.PrintWindow(ctypes.c_void_p(h),view,flags) or not can_read(target):
            return b""
        win32gui.SelectObject(buf,old)
        old=None
        # BITMAPINFOHEADER, top-down RGB with 32 bits per pixel.
        header=(ctypes.c_int32*11)(40,w,-height,(32<<16)|1)
        pixels=ctypes.create_string_buffer(w*height*4)
        if gdi.GetDIBits(ctypes.c_void_p(int(dc)),ctypes.c_void_p(int(bitmap)),0,height,
                         pixels,ctypes.byref(header),0)!=height:
            return b""
        with Image.frombytes("RGB",(w,height),pixels.raw,"raw","BGRX",0,1) as im:
            im.thumbnail((1024,768),Image.Resampling.LANCZOS)
            if all(hi-lo<3 for lo,hi in im.getextrema()):
                return b""
            with io.BytesIO() as out:
                im.save(out,format="JPEG",quality=90)
                return out.getvalue()
    finally:
        if old:
            win32gui.SelectObject(buf,old)
        if bitmap:
            win32gui.DeleteObject(bitmap)
        if buf:
            win32gui.DeleteDC(buf)
        win32gui.ReleaseDC(h,dc)


def capture(target):
    result = subprocess.run([sys.executable,"-B",str(Path(__file__).resolve()),"--window"],
                            input=json.dumps(target).encode(), stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, timeout=4,creationflags=subprocess.CREATE_NO_WINDOW)
    return result.stdout if result.returncode == 0 and result.stdout.startswith(b"\xff\xd8") else b""


class WindowFeed:
    def __init__(self, blocked=(), now=time.monotonic, grab=capture):
        self.blocked = set(blocked)
        self.now,self.grab = now,grab
        self.lock = threading.RLock()
        self.version = 0
        self.next = 0
        self.reset()

    def reset(self, pick=False):
        with self.lock:
            self.version += 1
            self.target = self.image = self.at = None
            self.pick_at = self.now()+5 if pick else None
            self.enabled = False
            self.failed = False

    def enable(self, version):
        with self.lock:
            if self.target and self.version == version and not self.enabled:
                self.enabled = True

    def info(self):
        with self.lock:
            state = ("picking" if self.pick_at is not None else "off" if not self.target else
                     "confirm" if not self.enabled else "ready" if self.image else
                     "unavailable" if self.failed else "waiting")
            return dict(state=state, app=self.target[-1] if self.target else "", version=self.version)

    def current(self):
        with self.lock:
            if self.at is not None and self.now()-self.at>=PERIOD:
                self.image=self.at=None
            return self.image, self.version, self.enabled

    def poll(self):
        with self.lock:
            now=self.now()
            self.current()
            if self.pick_at is not None and now>=self.pick_at:
                self.pick_at=None
                target=identify(win32gui.GetForegroundWindow())
                if target and target[1] not in self.blocked and can_read(target):
                    self.target=target
            target=self.target
            if not target:
                return
            if identify(target[0])!=target:
                self.reset()
                return
            if not self.enabled or now<self.next or not can_read(target):
                return
            version=self.version
            self.next=now+PERIOD
        try:
            result=self.grab(target)
        except (subprocess.TimeoutExpired,OSError):
            result=b""
        with self.lock:
            if self.version==version and self.enabled:
                if result and can_read(target):
                    self.image,self.at=result,now
                    self.failed=False
                else:
                    self.failed=True


if __name__=="__main__" and sys.argv[1:]==["--window"]:
    sys.stdout.buffer.write(snapshot(tuple(json.loads(sys.stdin.buffer.read(4096)))))
