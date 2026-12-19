"""One bounded, in-memory read of the monitor containing the pointer. No fallback."""
import ctypes as ct
import io
import json
from pathlib import Path
import subprocess
import sys
import time

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parent))


def physical_dpi():
    user=ct.windll.user32
    if not user.SetProcessDpiAwarenessContext(ct.c_void_p(-4)):
        current=user.GetThreadDpiAwarenessContext
        current.restype=ct.c_void_p
        if not user.AreDpiAwarenessContextsEqual(ct.c_void_p(current()),ct.c_void_p(-4)):
            raise RuntimeError("per-monitor DPI unavailable")


if __name__=="__main__":
    physical_dpi()

import win32api
import win32gui as gui
import fish_window as win


def selection(panel):
    """Pin the chat window and cursor display at submit time. No pixels yet."""
    try:
        hwnd=gui.GetParent(panel.winfo_id())
        if not hwnd or gui.GetForegroundWindow()!=hwnd:
            return None
        target=win.identify(hwnd)
        region=scope(target)
        if region:
            return target,region,time.monotonic()+5
    except Exception:
        pass
    return None


def scope(target):
    from policy import fullscreen
    try:
        if not target or not win.can_read(target) or fullscreen():
            return None
        h=win32api.MonitorFromPoint(win32api.GetCursorPos(),0)
        if not h:
            return None
        l,t,r,b=win32api.GetMonitorInfo(h)["Monitor"]
        if min(r-l,b-t)<120 or (r-l)*(b-t)>10_000_000:
            return None
        return int(h),l,t,r,b
    except Exception:
        return None


def encode(im):
    from PIL import Image
    im.thumbnail((1024,768),Image.Resampling.LANCZOS)
    if all(hi-lo<3 for lo,hi in im.getextrema()):
        return b""
    with io.BytesIO() as out:
        im.save(out,format="JPEG",quality=88)
        return out.getvalue()


def pixels(target,region):
    from PIL import Image
    if not region or scope(target)!=region:
        return b""
    _,x,y,r,b=region
    w,h=r-x,b-y
    dc=gui.GetDC(0)
    if not dc:
        return b""
    dest=bmp=old=None
    try:
        dest=gui.CreateCompatibleDC(dc)
        bmp=gui.CreateCompatibleBitmap(dc,w,h)
        old=gui.SelectObject(dest,bmp)
        if scope(target)!=region:
            return b""
        # SRCCOPY | CAPTUREBLT includes visible layered windows such as Live2D.
        gui.BitBlt(dest,0,0,w,h,dc,x,y,0x00CC0020 | 0x40000000)
        if scope(target)!=region:
            return b""
        gui.SelectObject(dest,old)
        old=None
        header=(ct.c_int32*11)(40,w,-h,(32<<16)|1)
        raw=ct.create_string_buffer(w*h*4)
        if ct.windll.gdi32.GetDIBits(ct.c_void_p(int(dc)),ct.c_void_p(int(bmp)),0,h,
                                     raw,ct.byref(header),0)!=h or scope(target)!=region:
            return b""
        with Image.frombytes("RGB",(w,h),raw.raw,"raw","BGRX",0,1) as im:
            return encode(im)
    finally:
        if old:
            gui.SelectObject(dest,old)
        if bmp:
            gui.DeleteObject(bmp)
        if dest:
            gui.DeleteDC(dest)
        gui.ReleaseDC(0,dc)


def capture(target,region,stop):
    from owned_engine import Job
    if not region or stop.is_set() or scope(target)!=region:
        return b""
    job=Job(background=True)
    try:
        proc=job.launch([sys.executable,"-I","-B","-X","utf8",str(Path(__file__).resolve()),"--one"],
                        stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
        with proc.stdin:
            proc.stdin.write(json.dumps([target,region]).encode("ascii"))
        # communicate() resumes the same reader thread across TimeoutExpired on Windows.
        proc.stdin=None
        end=time.monotonic()+4
        while not stop.is_set() and time.monotonic()<end:
            try:
                out,_=proc.communicate(timeout=.08)
            except subprocess.TimeoutExpired:
                continue
            if (not proc.returncode and out.startswith(b"\xff\xd8") and not stop.is_set()
                    and scope(target)==region):
                return out
            break
        return b""
    finally:
        job.close()
        if job.proc and job.proc.stdout and not job.proc.stdout.closed:
            job.proc.communicate(timeout=1)


if __name__=="__main__" and sys.argv[1:]==["--one"]:
    target,region=json.loads(sys.stdin.buffer.read(4096))
    sys.stdout.buffer.write(pixels(tuple(target),tuple(region)))
