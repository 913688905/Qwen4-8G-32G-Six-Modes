"""Routing and desktop protection shared by the API and the command-line adapter."""
import ctypes as ct
import time
from ctypes import wintypes as wt
from dataclasses import asdict, dataclass

from catalog import BASALT_MAX, HUMAN, LONG, PORTABLE, PUBLIC, WINDOWS, candidate
from paths import GIB, REG, arg, set_arg
from portable_limits import ENGINE_COMMIT_GIB, IMAGE_COMMIT_GIB, IMAGE_RAM_GIB
from resources import Busy, require, sample
from routing import SAFE_128, Capacity, decide, timeout_seconds
from runtime_profiles import LARGE, NUMBERS, SMALL, allocation, is_dedicated, serving_profile


@dataclass(frozen=True)
class Plan:
    mode: str
    key: str
    engine: str
    prompt: int
    output: int
    total: int
    window: int
    capacity: int
    pictures: int
    reuse: bool
    timeout_s: int
    needs_ram_gib: float
    needs_vram_mib: int
    vram_reserve_mib: int
    pool_workers: int

    def json(self):
        return asdict(self)


def portable_window(total, pictures=0):
    if type(total) is not int or total < 1:
        raise ValueError("invalid token total")
    for window in WINDOWS:
        if total<=window and (not pictures or window>=8192):
            return window
    raise Capacity("portable limit 32768 including reply and image budget")


def requested(req):
    model = req.get("model","qwen4-local")
    if not isinstance(model,str):
        raise ValueError("invalid model")
    model=model.lower().strip()
    if model in ("qwen4","qwen4-local","auto","default",""):
        return req.get("mode") or "auto"
    alias = model.removeprefix("qwen4-mode-")
    if alias not in (*PUBLIC,PORTABLE,"portable","5b",*REG["modes"]):
        raise ValueError("choose a model listed by /v1/models")
    if req.get("mode") and str(req["mode"]).lower() != alias:
        raise ValueError("conflicting mode and model")
    return alias


def plan(req,data,prompt,pictures,sm,active=None,*,device=None,dedicated_text=False,portable_fast=False):
    output=data["max_tokens"]
    if type(prompt) is not int or prompt<1 or type(output) is not int or output<1:
        raise ValueError("positive input and output budgets required")
    total=prompt+output
    raw=requested(req).strip().lower() or "auto"
    explicit=PUBLIC.get(raw,raw)
    locked=req.get("context_window")
    if "context_window" in req and (type(locked) is not int or locked not in (SMALL,LARGE)
                                    or explicit not in NUMBERS):
        raise ValueError("context_window requires explicit mode 1 to 5")
    if raw in ("6",PORTABLE,"portable"):
        target=PORTABLE
        window=portable_window(total,pictures)
        # Leave a warm, larger window alone until the next idle release.
        cap=active.capacity if active and active.key==target and active.capacity>=window else window
        c=candidate(target,cap)
        if portable_fast and cap<=8192:
            set_arg(c.cfg,"--pool-workers",6)
        if pictures:
            c.ram=max(c.ram,IMAGE_RAM_GIB)
    elif explicit in NUMBERS:
        target=explicit
        cap=window=locked or (LARGE if target==HUMAN and total>SAFE_128 else SMALL)
        if total>cap:
            raise Capacity(f"input and reply require {total} tokens, exceeding {cap} for mode {NUMBERS[target]}")
        if "basalt" in target and sm!=120:
            raise ValueError("explicit Basalt requires sm_120")
        matched=bool(sm==120 and device and device.get("vram_total_mib")==8151)
        # The aggressive 4 profile is a local launch option, never a remote request flag.
        eligible=(dedicated_text and matched and target==BASALT_MAX and cap==SMALL
                  and not pictures and total<=102400 and
                  (is_dedicated(active) or (active is None and device.get("vram_free_mib",0)>=7550
                                           and device.get("ram_free_gib",0)>=22.6)))
        # A loaded model has already consumed its admission budget. Hold its current
        # size throughout a session, including document follow-ups and images.
        same=active is not None and active.key==target and active.capacity==cap
        human_12=(matched and target==HUMAN and cap==SMALL and (
            (active is None and device.get("ram_free_gib",0)>=23.0)
            or (same and arg(active.cfg,"--resident-budget-gib")=="12")))
        standard_896=(matched and target==PUBLIC["1"] and cap==SMALL and (
            (active is None and device.get("ram_free_gib",0)>=22.0
             and device.get("vram_free_mib",0)>=7450)
            or (same and allocation(active)[0]==896)))
        c=serving_profile(target,cap,matched=matched,dedicated=eligible,human_12=human_12,
                          standard_896=standard_896)
    else:
        choice=decide(prompt,output,LONG if raw=="5b" else raw,task=req.get("task","daily"),
                      effort=data["reasoning_effort"],sm=sm)
        target=choice.mode
        c=serving_profile(target,SMALL) if target in NUMBERS else candidate(target)
        cap=window=c.capacity
    reuse=bool(active and active.key==target and active.capacity==cap and active.launch_id==c.launch_id)
    number=next((k for k,v in PUBLIC.items() if v==target),"5")
    timeout=timeout_seconds(prompt,target,output)
    if target==HUMAN and cap==LARGE and pictures:
        # Cold IQ4 input with an image took 1038 s at 500K. The plain-text
        # estimate could otherwise time out at ~700 s just below 480K.
        timeout=max(timeout,min(2400,180+prompt//450+max(256,output)//18))
    route=Plan(number,target,c.backend,prompt,output,total,window,cap,pictures,reuse,
               timeout,c.ram,c.vram,*allocation(c))
    return route,c


class Performance(ct.Structure):
    _fields_=[("cb",wt.DWORD)]+[(n,ct.c_size_t) for n in (
        "commit","limit","peak","physical","available","system_cache","kernel","paged","nonpaged","page")]+[
        (n,wt.DWORD) for n in ("handles","processes","threads")]


def commit_free():
    result=Performance()
    result.cb=ct.sizeof(result)
    if not ct.windll.psapi.GetPerformanceInfo(ct.byref(result),result.cb):
        raise Busy("cannot check commit limit")
    return (result.limit-result.commit)*result.page/GIB


def fullscreen():
    """Geometry only. No window title, pixels, keystrokes, or application identity."""
    user=ct.windll.user32
    user.GetForegroundWindow.restype=wt.HWND
    user.GetShellWindow.restype=wt.HWND
    user.GetDesktopWindow.restype=wt.HWND
    hwnd=user.GetForegroundWindow()
    if not hwnd or hwnd in (user.GetShellWindow(),user.GetDesktopWindow()):
        return False
    rect=wt.RECT()
    if not user.GetWindowRect(wt.HWND(hwnd),ct.byref(rect)):
        return True
    user.MonitorFromWindow.restype=wt.HANDLE
    monitor=user.MonitorFromWindow(wt.HWND(hwnd),2)
    class MonitorInfo(ct.Structure):
        _fields_=[("size",wt.DWORD),("monitor",wt.RECT),("work",wt.RECT),("flags",wt.DWORD)]
    m=MonitorInfo()
    m.size=ct.sizeof(m)
    if not monitor or not user.GetMonitorInfoW(wt.HANDLE(monitor),ct.byref(m)):
        return True
    region=m.monitor
    return (rect.left<=region.left and rect.right>=region.right and rect.top<=region.top and rect.bottom>=region.bottom)


class DesktopLoadBusy(Busy):
    """Repeated high utilization can briefly include the just-finished reply."""


def desktop_row(s,image):
    require(s,3.6 if image else 2.8,750,max_temp=79)
    if s.get("gpu_pct") is None or s.get("cpu_pct") is None:
        raise Busy("desktop load unavailable")


def check_pressure(readings, *, is_full, image=False):
    if is_full or len(readings)<2:
        raise Busy("foreground in use")
    for s in readings:
        desktop_row(s,image)
    for what,threshold in (("gpu_pct",55),("cpu_pct",70)):
        if sum(1 for x in readings if x[what]>=threshold)>=2:
            raise DesktopLoadBusy("desktop under load")


def desktop_preflight(*, warm=False, image=False, recheck=None):
    if recheck and not warm:
        raise Busy("cold starts do not retry")
    need=(3 if image else 2) if warm else (IMAGE_COMMIT_GIB if image else ENGINE_COMMIT_GIB)
    readings=[]
    deadline=time.monotonic()+1.2 if recheck else None
    for i in range(8 if recheck else 3):
        if i or recheck:
            time.sleep(.13)
        if recheck:
            recheck()
        if fullscreen():
            raise Busy("foreground in use")
        if commit_free()<need:
            raise Busy("Windows commit limit")
        s=sample()
        desktop_row(s,image)
        readings.append(s)
        if deadline is not None and time.monotonic()>deadline:
            raise Busy("load recheck timed out")
    # Every sample must satisfy the hard floors. Utilization uses three fresh samples.
    check_pressure(readings[-3:],is_full=fullscreen(),image=image)
    return readings[-1]


def dedicated_preflight(c):
    for i in range(3):
        if i:
            time.sleep(.3)
        if fullscreen() or commit_free()<25:
            raise Busy("desktop active or Windows commit limit")
        require(sample(),c.ram,c.vram,basalt=True,max_temp=60,max_gpu=6,max_cpu=55)


class DesktopGuard:
    def __init__(self):
        self.pressure=0

    def __call__(self,s,phase):
        if phase=="cleanup":
            return
        if phase in ("launch","before_turn"):
            if fullscreen():
                raise Busy("foreground in use")
            return
        # During inference NVML includes our own work. High GPU usage alone cannot identify a game.
        if s["vram_free_mib"]<450 or s["ram_free_gib"]<1.8 or s["gpu_temp_c"]>=83:
            raise Busy("desktop reserve exhausted")
        low=fullscreen() or s["ram_free_gib"]<2.5 or s["vram_free_mib"]<650
        self.pressure=self.pressure+1 if low else 0
        if self.pressure>=2:
            raise Busy("protecting foreground work")
