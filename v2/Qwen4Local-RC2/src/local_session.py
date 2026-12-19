"""One model at a time, inside one owned Windows job. No persistent chat transcripts."""
import os
import tempfile
from copy import deepcopy
from dataclasses import replace
import threading
import time
import uuid
from contextlib import contextmanager

import psutil

from basalt_release import verified_registry
from catalog import HUMAN, PORTABLE, PUBLIC
from live_profiles import actual_limit
from runtime_profiles import DedicatedBusy, NUMBERS, is_dedicated, memory_guard
from contract import ObservationCount, budget
from measure import ask
from owned_engine import Engine
from paths import RUNTIME, remaining
from policy import DesktopGuard, DesktopLoadBusy, commit_free, dedicated_preflight, desktop_preflight, fullscreen, plan, requested
from resources import Busy, require, sample


def engine_processes():
    names={"strata.exe","basalt.exe","strata-vision.exe","llama-server.exe"}
    return {(p.pid,p.info["create_time"]) for p in psutil.process_iter(["name","create_time"])
            if (p.info["name"] or "").lower() in names}


def wait_after_basalt(owned,c):
    # A child can outlive the job root and its GPU allocation. Never act on a PID.
    deadline=time.monotonic()+4
    for _ in range(21):
        live=engine_processes()
        if live-owned:
            raise Busy("another model engine is active")
        budget=deadline-time.monotonic()
        if budget<=0:
            break
        if not live:
            s=sample()
            if s["ram_free_gib"]>=c.ram and s["vram_free_mib"]>=c.vram:
                return
        time.sleep(min(.2,budget))
    raise Busy("previous engine still releasing resources")


def make_id():
    return "chatcmpl-"+uuid.uuid4().hex


def response(r, route, request_id):
    msg={"role":"assistant","content":r["answer"]}
    if r["tool_calls"]:
        msg["tool_calls"]=r["tool_calls"]
    return {"id":request_id, "object":"chat.completion","created":int(time.time()),
            "model":"qwen4-mode-"+route.mode,
            "choices":[{"index":0,"message":msg,"finish_reason":r["finish"]}],
            "usage":r["usage"],"route":route.json(),
            "timings":{"first_token_s":r["ttft_s"],"visible_s":r["visible_s"],"generation_s":r["elapsed_s"]}}


class LocalSession:
    def __init__(self, *, idle=240, portable_idle=30, agent=False, private_vision=False, dedicated_text=False,
                 portable_fast=False, observation_cache=False, companion_gpu=False, xiaoqian=False):
        self.private_vision=private_vision
        self.xiaoqian=xiaoqian
        self.cleanup_failed=False
        self.selected_note=None
        self._closed_message="小千 closed" if xiaoqian or observation_cache else "Fish closed"
        if companion_gpu and not (private_vision and observation_cache and not agent):
            raise ValueError("accelerated reader requires a private observation session")
        self.companion_gpu=bool(companion_gpu)
        self.gpu_reader=False
        self._brief = None
        self._observation = ObservationCount() if observation_cache and private_vision and not agent else None
        self.dedicated_text=dedicated_text
        self.portable_fast=portable_fast
        if not (1<=idle<=1800 and 1<=portable_idle<=1800):
            raise ValueError("idle limits must be 1 to 1800 seconds")
        self.idle=idle
        self.portable_idle=portable_idle
        self.agent=agent
        self.mutex=threading.Lock()
        self.engine=self.active=self.tmp=None
        self.last=0.0
        self.reason="cold"
        self.stop=threading.Event()
        self.thread=threading.Thread(target=self._reaper,name="qwen-idle",daemon=True)
        self.thread.start()

    @property
    def limit(self):
        return self.portable_idle if self.active and self.active.key==PORTABLE else self.idle

    def status(self):
        current=self.active
        now=time.monotonic()
        engine=self.engine
        return dict(service="Qwen4Local", busy=self.mutex.locked(), loaded=bool(engine and not engine.abort and current),
                    mode=current.key if current else None,capacity=current.capacity if current else 0,
                    idle_remaining_s=max(0,round(self.last+self.limit-now,1)) if current and not self.mutex.locked() else None,
                    idle_seconds=self.idle,portable_idle_seconds=self.portable_idle,
                    last_release=self.reason, pid=os.getpid(), dedicated_text=self.dedicated_text,
                    portable_fast=self.portable_fast,
                    gateway_memory_mib=round(psutil.Process().memory_info().rss/(1<<20),2))

    @contextmanager
    def exclusive(self):
        if self.stop.is_set() or remaining()<=0 or not self.mutex.acquire(False):
            raise Busy("model in use or stopped")
        try:
            if self.stop.is_set():
                raise Busy("gateway stopped")
            self._expire()
            yield
        finally:
            self.mutex.release()

    def _expire(self):
        if self.engine and (self.engine.abort or not self.engine.job or self.engine.job.proc.poll() is not None):
            self.unload("protection")
        elif self.engine and time.monotonic()-self.last >= self.limit:
            self.unload("idle")

    def _reaper(self):
        while not self.stop.wait(.4):
            brief = self._brief
            if brief:
                try:
                    brief.expire()
                except Exception:
                    self._cleanup_failure()
            if self.mutex.acquire(False):
                try:
                    self._expire()
                except Exception:
                    self._cleanup_failure()
                finally:
                    self.mutex.release()

    def _cleanup_failure(self):
        self.reason="cleanup_error"
        self.cleanup_failed=True
        if self.private_vision:
            self.stop.set()

    def brief_chat(self, enabled):
        """Set by the standalone panel only, under exclusive(), before admission."""
        if enabled and (not self.private_vision or self.agent or not self.mutex.locked()):
            raise PermissionError("private chat only")
        if self._brief and (not enabled or (self.xiaoqian and self._brief.failed)):
            old, self._brief = self._brief, None
            old.close()
        if enabled and not self._brief:
            from brief_tokenizer import BriefTokenizer
            self._brief = BriefTokenizer(self.stop, bounded=self.xiaoqian)

    def unload(self, reason="requested"):
        # Retire the old object even if an in-flight tokenizer completes after this point.
        self.discard_observation()
        engine,tmp=self.engine,self.tmp
        if reason=="protection" and is_dedicated(self.active):
            self.dedicated_text=False
            reason="dedicated_guard"
        self.active=self.engine=self.tmp=None
        self.gpu_reader=False

        self.reason=reason
        self.last=0.0
        try:
            try:
                try:
                    self.brief_chat(False)
                finally:
                    if engine:
                        engine.close()
            finally:
                if tmp:
                    self.tmp=tmp
                    tmp.cleanup()
                    self.tmp=None
        except BaseException:
            self._cleanup_failure()
            raise
        return {"status":"unloaded","released":engine is not None}

    def close(self):
        self.stop.set()
        self.thread.join(2)
        with self.mutex:
            self.unload("shutdown")

    def finish_observation(self, success):
        """Keep just the versioned token count after a successful private snapshot."""
        if not self.xiaoqian or not self.private_vision or self.agent or not self.mutex.locked():
            raise PermissionError("private observation only")
        if self.engine is None:
            self.discard_observation()
            return
        saved = None
        if (success and self._observation is not None and not self.engine.abort
                and self.active and self.active.key==PORTABLE and self.active.capacity==8192):
            saved=self._observation.entry
        retiring=self.engine
        self.unload("after_view")
        if saved and not retiring.abort and not self.cleanup_failed and not self.stop.is_set():
            # unload retired the old object. Never retain a counter process.
            self._observation.entry = saved

    def discard_observation(self):
        if self._observation is not None:
            self._observation = ObservationCount()

    def prepare(self,req,*,internal_tools=False):
        if not isinstance(req,dict) or (req.get("mode") is not None and not isinstance(req["mode"],str)):
            raise ValueError("invalid request or mode")
        choice=requested(req).strip().lower()
        explicit_human=choice in ("5",HUMAN)
        tools=self.agent or internal_tools
        data,n,pictures=budget(req,tools=tools,base=HUMAN if explicit_human else PUBLIC["1"],
                                observation=self._observation, warm=bool(self.active),
                                brief=self._brief if self.private_vision and not tools else None,
                                stop=self.stop if self.xiaoqian else None)
        device={} if choice in ("6","portable",PORTABLE) else sample()
        sm=device.get("sm",0)
        route,cfg=plan(req,data,n,pictures,sm,self.active,device=device,
                       dedicated_text=getattr(self,"dedicated_text",False),
                       portable_fast=getattr(self,"portable_fast",False))
        if cfg.key==HUMAN and not explicit_human:
            # Only auto can still select a different template at a boundary.
            _,m,_=budget(req,tools=tools,base=HUMAN)
            if m!=n:
                route,cfg=plan(req,data,m,pictures,sm,self.active,device=device)
                if cfg.key!=HUMAN and n>route.prompt:
                    raise ValueError("templates disagree at the routing boundary")
        return route,cfg,data

    def _check_reuse(self,c):
        if (self.stop.is_set() or not self.engine or self.engine.abort or not self.active
                or self.active.launch_id!=c.launch_id):
            self.unload("protection")
            raise Busy("session stopped")

    def _load(self,route,c):
        small=c.key==PORTABLE
        if route.reuse:
            self._check_reuse(c)
        elif self.engine:
            previous=self.active and self.active.backend=="basalt"
            if previous:
                owned={(pid,created) for pid,created in engine_processes()
                       if created is not None and self.engine.job and self.engine.job.owns(pid)}
            self.unload("switch")
            if previous:
                wait_after_basalt(owned,c)
        if small:
            image=bool(route.pictures)
            try:
                try:
                    stats=desktop_preflight(warm=route.reuse,image=image)
                except DesktopLoadBusy:
                    if (not route.reuse or self.private_vision or self.last<=0
                            or not 0<=time.monotonic()-self.last<=1.5):
                        raise
                    self._check_reuse(c)
                    stats=desktop_preflight(warm=True,image=image,recheck=lambda:self._check_reuse(c))
                if not route.reuse:
                    require(stats,c.ram,c.vram)
            except Busy:
                if self.engine:
                    self.unload("foreground")
                raise
        if route.reuse:
            self._check_reuse(c)
            return
        RUNTIME.mkdir(exist_ok=True,parents=True)
        if RUNTIME.resolve()!=RUNTIME.absolute():
            raise Busy("runtime folder is linked")
        self.tmp=tempfile.TemporaryDirectory(prefix="session-",dir=RUNTIME)
        try:
            # The template on self.active stays immutable for exact reuse checks.
            launch=deepcopy(c.cfg)
            reg=None
            if is_dedicated(c):
                dedicated_preflight(c)
            if c.backend=="strata":
                if launch.get("vision") or (small and self.private_vision):
                    folder=self.tmp.name
                    if " " in folder:
                        raise Busy("vision needs a space-free temporary path")
                    launch.setdefault("env",{}).update(TEMP=folder,TMP=folder,TMPDIR=folder)
                launch["fit_max_tokens"]=False
                launch["user_defaults"]["fit_max_tokens"]=False
            else:
                reg=verified_registry()
                launch["models"][0]["fit-max-tokens"]=False
                launch["server"]["request-lines"]=False
            idle=self.portable_idle if small else self.idle
            accelerated=False
            guard=DesktopGuard() if small else memory_guard(c) if c.key in NUMBERS else None
            if is_dedicated(c):
                floor=guard
                def guard(stats,phase):
                    floor(stats,phase)
                    if phase!="cleanup" and (fullscreen() or commit_free()<6):
                        raise Busy("desktop active or Windows commit pressure")
            if small and self.private_vision:
                desktop=guard
                if self.companion_gpu and image and c.capacity==8192:
                    from engine.portable_reader import try_reader, check_reader
                    accelerated=try_reader(launch,stats)
                def guard(stats,phase):
                    # The owned engine watcher can interrupt both launch and
                    # inference on EOF, without waiting for the chat mutex.
                    if self.stop.is_set():
                        raise Busy(self._closed_message)
                    if self.selected_note is not None and phase=="before_turn":
                        from companion_memory import selected_current
                        if not selected_current(self.selected_note):
                            raise Busy("note revoked")
                    desktop(stats,phase)
                    if accelerated:
                        check_reader(stats,phase)
            engine=Engine(os.path.join(self.tmp.name,"engine"),c.base,launch,ram=c.ram,vram=c.vram,
                          reg=reg,guard=guard,background=small,idle=max(60,idle+45),
                          telemetry=False,release_floor=c.vram,cancel=self.stop if self.private_vision else None,
                          quick_ready=small and self.xiaoqian and self.private_vision and image and not self.agent)
            self.engine=engine.__enter__()
            if c.backend=="basalt" and actual_limit(self.engine)!=c.capacity:
                raise Busy("effective KV capacity below requested window")
            self.active=deepcopy(c)
            self.gpu_reader=accelerated

        except BaseException as exc:
            self.unload("failed_launch")
            if is_dedicated(c) and isinstance(exc,Exception):
                self.dedicated_text=False
                raise DedicatedBusy("dedicated launch stopped") from exc
            raise

    def chat(self,req,*,callback=None,internal_tools=False,request_id=None):
        route,c,data=self.prepare(req,internal_tools=internal_tools)
        # A local adapter can specialize the profile in prepare(). Check its final form.
        matches=bool(self.active and self.active.launch_id==c.launch_id)
        if matches!=route.reuse:
            route=replace(route,reuse=matches)
        return self.complete(route,c,data,callback=callback,request_id=request_id)

    def complete(self,route,c,data,*,callback=None,request_id=None):
        self._load(route,c)
        request_id=request_id or make_id()
        try:
            result=ask(self.engine,"chat",data,estimate=route.prompt,timeout=route.timeout_s,save=False,
                       on_event=(lambda evt:callback(evt,route)) if callback else None)
            usage=result["usage"]
            if not usage.get("prompt_tokens") or usage["prompt_tokens"]>route.capacity-route.output:
                raise RuntimeError("unconfirmed context length")
            if route.pictures==0 and route.engine=="strata" and usage["prompt_tokens"]!=route.prompt:
                raise RuntimeError("backend prompt count differs from the plan")
            self.last=time.monotonic()
            return response(result,route,request_id)
        except BaseException as exc:
            protected=self.engine.abort if self.engine else None
            self.unload("protection" if protected else "error")
            if is_dedicated(c) and (protected or isinstance(exc,Busy)):
                self.dedicated_text=False
                raise DedicatedBusy("dedicated protection") from exc
            if protected:
                raise Busy("resource guard") from exc
            raise
