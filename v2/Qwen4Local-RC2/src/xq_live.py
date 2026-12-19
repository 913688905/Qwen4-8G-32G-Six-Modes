"""Optional live2d-py 1.1.1 child renderer. No chat, microphone or capture access."""
import json
import math
import random
from pathlib import Path, PureWindowsPath
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "avatars"
LIB = ROOT / "runtime/pet-renderer"
W, H = 240, 320
MIN_STEP, DEFAULT_STEP, MAX_STEP = 5, 10, 20
# Zoom steps are tenths. Keep the first six fields compatible with an open older shell.
X, Y, STOP, MOUTH, STATE, BEAT, STEP, REV = range(8)
FOLLOW = 8
BUSY = 9
STARTING, ACTIVE, NO_MOUTH, FAILED = 0, 1, 2, -1
IDLE_FPS, INTERACTIVE_FPS = 24, 30
HOLD_SECONDS = .7


def dimensions(step):
    step=max(MIN_STEP,min(MAX_STEP,int(step)))
    return W*step//10,H*step//10


def geometry(state):
    revision=state[REV] if len(state)>REV else 0
    x,y=state[X],state[Y]
    step=state[STEP] if len(state)>STEP else DEFAULT_STEP
    if len(state)>REV and (revision%2 or revision!=state[REV]):
        return None  # Tk is still publishing a new position and size.
    return x,y,*dimensions(step)


def gaze_target(slot, layout, cursor):
    """Screen coordinates, with the origin at the eyes in each preview."""
    if cursor is None:
        return 0.,0.
    x,y,w,h=layout
    dx=cursor[0]-(x+w*.54)
    dy=y+h*(.28 if slot=="chibi" else .183)-cursor[1]
    radius=math.hypot(dx,dy,max(140.,w*.65))
    return dx/radius,dy/radius


class FramePacer:
    """Pace drawing separately from polling GLFW and checking the parent."""
    def __init__(self):
        self.due=0.
        self.active_until=0.
        self.last_target=None

    def schedule(self,now,target,engaged):
        if engaged or (self.last_target is not None and target!=self.last_target):
            self.active_until=now+HOLD_SECONDS
        self.last_target=target
        fps=INTERACTIVE_FPS if now<self.active_until else IDLE_FPS
        interval=1./fps
        # Preserve cadence through small wake-up delays. Never burst after a stall.
        base=now if now-self.due>interval*.5 else self.due
        self.due=base+interval


class Gaze:
    def __init__(self,model):
        ids=set(model.GetParamIds())
        self.axes=[]
        self.xy=(0.,0.)
        self.elapsed=0.
        self.breath=None
        if "ParamBreath" in ids:
            self.breath=(model.GetParamMinById("ParamBreath"),model.GetParamMaxById("ParamBreath"))
        for key,axis,scale in (("ParamEyeBallX",0,.85),("ParamEyeBallY",1,.70),
                               ("ParamAngleX",0,18.),("ParamAngleY",1,12.)):
            if key in ids:
                self.axes.append((key,axis,scale,model.GetParamMinById(key),
                                  model.GetParamMaxById(key),model.GetParamDefaultById(key)))

    def apply(self,model,target,dt):
        alpha=1-math.exp(-max(dt,0.)/.12)
        self.xy=tuple(a+(b-a)*alpha for a,b in zip(self.xy,target))
        # Cubism's built-in breathing also drives head roll and body rotation.
        # Animate only the breath channel. Head angles come solely from the pointer.
        if self.breath:
            self.elapsed=(self.elapsed+max(dt,0.))%4.6
            lo,hi=self.breath
            v=.30-.24*math.cos(math.tau*self.elapsed/4.6)
            model.SetParamById("ParamBreath",lo+(hi-lo)*v)
        for key,axis,scale,lo,hi,base in self.axes:
            model.SetParamById(key,max(lo,min(hi,base+self.xy[axis]*scale)))


class IdleFan:
    """Coordinate the fan, free hand and torso. Leave head pose to Gaze."""
    def __init__(self,model,now,uniform=random.uniform):
        self.uniform=uniform
        self.last=now
        self.due=now+uniform(20,35)
        self.started=None
        self.arm=None
        self.torso=None
        if "ParamBodyAngleZ" in model.GetParamIds():
            key="ParamBodyAngleZ"
            base=model.GetParamDefaultById(key)
            self.torso=base,min(2.5,base-model.GetParamMinById(key))
        key="ParamArmLSwing"
        if key in model.GetParamIds():
            base=model.GetParamDefaultById(key)
            self.arm=base,.26*(model.GetParamMaxById(key)-base)

    def apply(self,model,now,busy):
        gap=now-self.last
        self.last=now
        if self.started is None:
            if busy or gap>1:
                self.due=max(self.due,now+4)
            if now<self.due:
                return
            self.started=now
            self.duration=self.uniform(3.6,5.6)
        elapsed=now-self.started
        if busy or gap>1 or elapsed>=self.duration:
            self.started=None
            self.due=now+self.uniform(45,90)
            model.SetParamById("ParamFanFolded",0.)
            if self.arm:
                model.SetParamById("ParamArmLSwing",self.arm[0])
            if self.torso:
                model.SetParamById("ParamBodyAngleZ",self.torso[0])
            return
        edge=min(elapsed,self.duration-elapsed)
        # In this rig 0.5..1 blends two different fan meshes. Move the hand
        # to the turning point and switch meshes without showing a double fan.
        folded=1. if edge>=.52 else .25*(1.-math.cos(math.pi*edge/.52))
        model.SetParamById("ParamFanFolded",folded)
        if self.arm:
            phase=min(1.,edge/.86)
            model.SetParamById("ParamArmLSwing",self.arm[0]+self.arm[1]*.5*(1.-math.cos(math.pi*phase)))
        if self.torso:
            # Follow the rig's -2.5 degree accent then relax to -1.5.
            # The return starts a little after the free hand starts moving.
            rise=.5-.5*math.cos(math.pi*min(1.,elapsed/.60))
            settle=.8+.2*math.cos(math.pi*min(1.,max(0.,elapsed-.60)/.60))
            release=.5-.5*math.cos(math.pi*min(1.,(self.duration-elapsed)/.76))
            base,amplitude=self.torso
            model.SetParamById("ParamBodyAngleZ",base-amplitude*rise*settle*release)


def slot_dir(slot, base=ASSETS):
    if slot not in ("girl", "chibi"):
        raise ValueError("slot")
    folder = base / slot
    if not folder.is_dir() or folder.resolve() != folder.absolute():
        raise ValueError("folder")
    return folder


def asset(folder, name, suffix):
    if not isinstance(name, str) or not name or ":" in name or "\\" in name:
        raise ValueError("filename")
    if any(x in ("", ".", "..") or x.rstrip(" .") != x or PureWindowsPath(x).is_reserved()
           for x in name.split("/")):
        raise ValueError("filename")
    p = folder / name
    if (not p.name.lower().endswith(suffix) or not p.is_file() or
            p.resolve() != p.absolute() or not p.resolve().is_relative_to(folder.resolve())
            or not 0 < p.stat().st_size <= 64 * 1024 ** 2):
        raise ValueError("resource")
    if suffix == ".png":
        with p.open("rb") as f:
            h = f.read(24)
        if (len(h) != 24 or h[:8] != b"\x89PNG\r\n\x1a\n" or h[12:16] != b"IHDR" or
                any(not 0 < int.from_bytes(h[i:i+4],"big") <= 4096 for i in (16,20))):
            raise ValueError("image")
    return p


def unique(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate field")
    return result


def model_path(slot, base=ASSETS):
    folder = slot_dir(slot, base)
    files = list(folder.glob("*.model3.json"))
    if len(files) != 1:
        raise ValueError("one model per folder")
    p = asset(folder, files[0].name, ".model3.json")
    if p.stat().st_size > 1048576:
        raise ValueError("descriptor")
    model = json.loads(p.read_text("utf-8-sig"), object_pairs_hook=unique)
    refs = model["FileReferences"]
    if (model["Version"] != 3 or not isinstance(refs, dict) or
            set(refs) - {"Moc","Textures","Physics","Pose","UserData","DisplayInfo","Expressions","Motions"}):
        raise ValueError("unsupported file references")
    moc = asset(folder, refs["Moc"], ".moc3")
    with moc.open("rb") as f:
        if f.read(4) != b"MOC3":
            raise ValueError("moc3")
    textures = refs["Textures"]
    if not isinstance(textures, list) or not 1 <= len(textures) <= 4:
        raise ValueError("textures")
    for value in textures:
        asset(folder, value, ".png")
    for key in ("Physics","Pose","UserData","DisplayInfo"):
        if key in refs:
            asset(folder, refs[key], ".json")
    for entry in refs.get("Expressions", []):
        asset(folder, entry["File"], ".json")
    for group in refs.get("Motions", {}).values():
        for entry in group:
            asset(folder, entry["File"], ".json")
            if entry.get("Sound"):
                asset(folder, entry["Sound"], ".wav")
    return p


def supports_fan(model,path):
    if "ParamFanFolded" not in model.GetParamIds():
        return False
    motions=json.loads(path.read_text("utf-8-sig"))["FileReferences"].get("Motions",{})
    return bool(motions.get("FanOpen") and motions.get("FanFolded")
                and model.GetParamDefaultById("ParamFanFolded")==0
                and model.GetParamMinById("ParamFanFolded")<=0
                and model.GetParamMaxById("ParamFanFolded")>=1)


def publish_reference(gl,fb,reference):
    """One read of this renderer's transparent back buffer. Never read the desktop."""
    try:
        from PIL import Image
        from xq_identity import Avatar
        w,h=fb
        if not (0<w<=2048 and 0<h<=2048):
            return
        raw=gl.glReadPixels(0,0,w,h,gl.GL_RGBA,gl.GL_UNSIGNED_BYTE)
        im=Image.frombytes("RGBA",(w,h),raw,"raw","RGBA",0,-1)
        data=Avatar.snapshot((0,0,w,h),im).template
        if any(alpha>=248 for alpha in data[3::4]):
            reference[1:]=data
            reference[0]=1  # one writer, one publication per renderer
    except Exception:
        # An unsupported readback must not bring down the character.
        reference[0]=0


def renderer(state, slot, probe=False, per_monitor=False, reference=None):
    """Runs in a private spawn process. probe only initializes a hidden GL context."""
    import ctypes
    from ctypes.wintypes import POINT
    import multiprocessing as mp
    parent = mp.parent_process()
    window = model = None
    started = initialized = False
    try:
        if per_monitor:
            ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        else:
            ctypes.windll.user32.SetProcessDPIAware()
        path = None if probe else model_path(slot)
        if LIB.resolve() != LIB or not (LIB / "live2d").is_dir():
            raise RuntimeError("missing optional libraries")
        sys.path.insert(0, str(LIB))
        import glfw
        import live2d
        from OpenGL import GL
        if live2d.__version__ != "1.1.1" or not glfw.init():
            raise RuntimeError("renderer unavailable")
        started = True
        for key, val in ((glfw.VISIBLE,0),(glfw.DECORATED,0),(glfw.FLOATING,1),
                         (glfw.FOCUS_ON_SHOW,0),(glfw.MOUSE_PASSTHROUGH,1),
                         (glfw.TRANSPARENT_FRAMEBUFFER,1),(glfw.RESIZABLE,0)):
            glfw.window_hint(key,val)
        initial=geometry(state) or (0,0,W,H)
        extent=initial[2:]
        window = glfw.create_window(*extent,"Xiaoqian Live2D",None,None)
        if not window or not glfw.get_window_attrib(window,glfw.TRANSPARENT_FRAMEBUFFER):
            raise RuntimeError("no transparent framebuffer")
        glfw.make_context_current(window)
        glfw.swap_interval(0)
        live2d.init()
        initialized = True
        live2d.glInit()
        model = live2d.Model()
        live2d.clearBuffer(0,0,0,0)
        glfw.swap_buffers(window)
        if probe:
            for name in ("LoadModelJson","GetParamIds","Resize","SetParamById","SetAutoBlink",
                         "SetAutoBreath","Update","Draw","DestroyRenderer"):
                if not callable(getattr(model, name)):
                    raise RuntimeError("API")
            state[STATE] = ACTIVE
            return
        model.LoadModelJson(str(path))
        model.SetAutoBlink(True)
        model.SetAutoBreath(False)
        has_mouth = "ParamMouthOpenY" in model.GetParamIds()
        gaze=Gaze(model)
        last_frame=time.perf_counter()
        fan=IdleFan(model,last_frame) if supports_fan(model,path) else None
        pos = size = None
        pace=FramePacer()
        moved=False
        while not state[STOP] and parent.is_alive() and not glfw.window_should_close(window):
            glfw.poll_events()
            now=time.perf_counter()
            layout=geometry(state)
            if layout is None:
                glfw.wait_events_timeout(.008)
                continue
            xy=layout[:2]
            if pos is not None and (xy!=pos or layout[2:]!=extent):
                moved=True
            if layout[2:]!=extent:
                extent=layout[2:]
                glfw.set_window_size(window,*extent)
            if xy != pos:
                glfw.set_window_pos(window,*xy)
                pos = xy
            fb = glfw.get_framebuffer_size(window)
            if min(fb) > 0 and now >= pace.due:
                if size != fb:
                    GL.glViewport(0,0,*fb)
                    model.Resize(*fb)
                    size = fb
                model.Update()
                # Same DPI context as the parent. No mouse hook, screen access or IPC.
                enabled=len(state)>FOLLOW and state[FOLLOW] and gaze.axes
                cursor=None
                if enabled:
                    point=POINT()
                    if ctypes.windll.user32.GetCursorPos(ctypes.byref(point)):
                        cursor=point.x,point.y
                target=gaze_target(slot,layout,cursor)
                gaze.apply(model,target,min(now-last_frame,.1))
                last_frame=now
                level = state[MOUTH]
                if fan:
                    fan.apply(model,now,moved or level or (len(state)>BUSY and state[BUSY]))
                pace.schedule(now,target,moved or level)
                moved=False
                if has_mouth and level:
                    model.SetParamById("ParamMouthOpenY", (level/100.)*(.58+.42*math.sin(26*now)))
                elif has_mouth:
                    model.SetParamById("ParamMouthOpenY",0.)
                live2d.clearBuffer(0,0,0,0)
                model.Draw()
                if state[STATE]==STARTING and reference is not None:
                    publish_reference(GL,fb,reference)
                glfw.swap_buffers(window)
                if state[STATE] == STARTING and not state[STOP] and parent.is_alive():
                    glfw.show_window(window)
                    state[STATE] = ACTIVE if has_mouth else NO_MOUTH
            state[BEAT] = (state[BEAT]+1)%1000000
            if min(fb)<=0:
                pace.due=0.
                glfw.wait_events_timeout(.15)
            else:
                # Keep position changes responsive between frames without spinning.
                wait=pace.due-time.perf_counter()
                if wait>0:
                    time.sleep(min(.016,wait))
    except Exception:
        state[STATE] = FAILED
    finally:
        if model is not None:
            if not probe and state[STATE] in (ACTIVE,NO_MOUTH):
                model.DestroyRenderer()
            del model
        if initialized:
            live2d.dispose()
        if window:
            glfw.destroy_window(window)
        if started:
            glfw.terminate()


class Live:
    def __init__(self, slot, x, y, *, probe=False, step=DEFAULT_STEP):
        if not probe:
            model_path(slot)
        import multiprocessing as mp
        ctx = mp.get_context("spawn")
        import ctypes
        user=ctypes.windll.user32
        user.GetThreadDpiAwarenessContext.restype=ctypes.c_void_p
        awareness=ctypes.c_void_p(user.GetThreadDpiAwarenessContext())
        per_monitor=bool(user.AreDpiAwarenessContextsEqual(awareness,ctypes.c_void_p(-4)))
        self.state = ctx.RawArray("i",[x,y,0,0,STARTING,0,step,0,1,0])
        from xq_identity import TEMPLATE_BYTES
        self.reference=ctx.RawArray("B",1+TEMPLATE_BYTES)
        self.child = ctx.Process(target=renderer,args=(self.state,slot,probe,per_monitor,self.reference),daemon=True)
        self.child.start()
        self.last = time.monotonic()
        self.beat = 0

    def place(self,x,y,step):
        # Tk is the single writer. A half-updated geometry must never be drawn.
        s=self.state
        if (x,y,step)!=(s[X],s[Y],s[STEP]):
            s[REV]+=1
            s[X],s[Y],s[STEP]=x,y,step
            s[REV]+=1

    def update(self, x, y, mouth):
        self.place(x,y,self.state[STEP])
        self.state[MOUTH]=max(0,min(100,int(mouth)))
        count = self.state[BEAT]
        if count != self.beat:
            self.last,self.beat = time.monotonic(),count
        if not self.child.is_alive() or time.monotonic()-self.last > (15 if not count else 5):
            return FAILED
        return self.state[STATE]

    def close(self):
        self.state[STOP] = 1
        self.child.join(.35)
        if self.child.is_alive():
            self.child.terminate()
            self.child.join(.5)
        if not self.child.is_alive():
            self.child.close()
