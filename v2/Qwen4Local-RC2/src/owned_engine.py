"""Isolate the installed switcher's launch path. Never adopt, switch or kill a foreign listener."""
import copy
import json
import msvcrt
import os
import secrets
import subprocess
import threading
import time
import uuid
from contextlib import contextmanager, nullcontext
from pathlib import Path

import psutil
import requests
import win32api
import win32con
import win32job

from bench_guard import heartbeat
from driver_guard import DriverFault, SystemGuard
from paths import BASE, MIB, PORT, REG, RUNTIME, arg, profile, remaining, stamp, switcher, write
from resources import Busy, Paging, Safety, require, sample, stats


@contextmanager
def lease():
    RUNTIME.mkdir(exist_ok=True)
    with (RUNTIME / "engine.lock").open("a+b") as f:
        f.seek(0)
        try:
            msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise Busy("local engine in use") from exc
        try:
            yield
        finally:
            f.seek(0)
            msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)


def listeners():
    return {c.laddr.port: c.pid for c in psutil.net_connections("tcp")
            if c.status == psutil.CONN_LISTEN and c.laddr.port in (8080, PORT)}


def clear_for_launch():
    heartbeat(start=True)
    if remaining() < 60:
        raise Busy("test deadline")
    if (BASE / "state/switching.lock").exists() or (BASE / "state/manual_stopped.flag").exists():
        raise Busy("legacy switcher locked or manually stopped")
    occupied = listeners()
    if occupied:
        raise Busy(f"port in use {occupied}")
    other = [(p.pid, p.info["name"]) for p in psutil.process_iter(["name"])
             if (p.info["name"] or "").lower() in ("strata.exe", "basalt.exe", "strata-vision.exe", "llama-server.exe")]
    if other:
        raise Busy(f"another model engine is active {other}")


class Job:
    """The process must join a kill-on-close job before it can run any code."""
    def __init__(self, *, memory_mib=None, single=False, background=False):
        self.background = background
        self.handle = win32job.CreateJobObject(None, "QwenLocal-" + uuid.uuid4().hex)
        flags = win32job.JobObjectExtendedLimitInformation
        limits = win32job.QueryInformationJobObject(self.handle, flags)
        limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if memory_mib:
            limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY
            limits["ProcessMemoryLimit"] = memory_mib*MIB
        if single:
            limits["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
            limits["BasicLimitInformation"]["ActiveProcessLimit"] = 1
        win32job.SetInformationJobObject(self.handle, flags, limits)
        self.proc = None

    def launch(self, *args, before_resume=None, **kwargs):
        if self.proc is not None:
            raise RuntimeError("duplicate engine launch")
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW | win32con.CREATE_SUSPENDED
        if self.background:
            kwargs["creationflags"] |= subprocess.BELOW_NORMAL_PRIORITY_CLASS
        p = self.proc = subprocess.Popen(*args, **kwargs)
        try:
            win32job.AssignProcessToJobObject(self.handle, int(p._handle))
            if before_resume:
                before_resume()
            psutil.Process(p.pid).resume()
        except BaseException:
            p.kill()
            p.wait(timeout=5)
            raise
        return p

    def owns(self, pid):
        if not self.handle or not pid or not self.proc or self.proc.poll() is not None:
            return False
        try:
            h = win32api.OpenProcess(win32con.PROCESS_QUERY_INFORMATION, False, pid)
            try:
                return bool(win32job.IsProcessInJob(h, self.handle))
            finally:
                h.Close()
        except OSError:
            return False

    def terminate_root(self, pid):
        """Handle upstream startup timeouts without ever using a PID-based process sweep."""
        if self.proc is None or pid != self.proc.pid:
            raise Busy("refusing to stop an unrelated process")
        if self.handle and self.proc.poll() is None:
            win32job.TerminateJobObject(self.handle, 3)

    def close(self):
        if self.handle:
            self.handle.Close()
            self.handle = None
        if self.proc:
            self.proc.wait(timeout=10)


def release_sample(floor, result):
    """CUDA allocations may outlive the listener for a few hundred ms on Windows."""
    after = sample()
    if floor and after["vram_free_mib"] < floor:
        result["immediate_after"] = after
        for n in range(20):
            time.sleep(.2)
            after = sample()
            result["release_polls"] = n + 1
            if after["vram_free_mib"] >= floor:
                break
    return after


class Engine:
    """All profile changes live in the supplied data directory only."""
    def __init__(self, directory, base, cfg=None, *, idle=300, ram=None, vram=None, reg=None, guard=None,
                 background=False, telemetry=True, release_floor=0, cancel=None, quick_ready=False):
        self.cancel = cancel
        self.quick_ready = bool(quick_ready)
        self.path = Path(directory).resolve()
        self.base = base
        self.reg = copy.deepcopy(reg or REG)
        self.info = copy.deepcopy(self.reg["modes"][base])
        self.backend = self.info["engine"]
        if self.quick_ready and (self.backend!="strata" or cancel is None or not background or telemetry):
            raise ValueError("private lazy Strata only")
        self.cfg = copy.deepcopy(cfg if cfg is not None else profile(base))
        self.idle = idle
        mem = self.info["memory_requirements"]
        self.ram = ram if ram is not None else mem["min_free_ram_before_launch_gib"]
        self.vram = vram if vram is not None else mem["min_free_vram_before_launch_mib"]
        self.guard = guard
        self.background = background
        self.telemetry = telemetry
        self.release_floor = release_floor
        if self.backend == "strata":
            self.cfg.update(log=str(self.path/"engine.log"), host="127.0.0.1", port=PORT, open_browser=False)
            self.info["max_context"] = int(arg(self.cfg, "--max-context"))
            if self.cfg.get("env", {}).get("STRATA_KV_GROW") == "1":
                raise ValueError("unsafe KV_GROW")
        else:
            self.cfg["server"].update(host="127.0.0.1", port=PORT)
            self.info["max_context"] = int(self.cfg["engine"]["max-context"])
        self.engine_log = self.path / ("engine.log" if self.backend == "strata"
                                       else f"runtime_{base}_{PORT}.server.log")
        self.http = requests.Session()
        self.http.trust_env = False
        self.key = secrets.token_hex(32)
        self.http.headers["Authorization"] = f"Bearer {self.key}"
        self.job = self.thread = self.held = None
        self.done = threading.Event()
        self.launch_lock = threading.Lock()
        self.driver = SystemGuard(RUNTIME / "engine-driver.json")
        self.stop_times = {}
        self.rows = []
        self.abort = None
        self.phase = "launch"
        self.active_until = float("inf")

    @property
    def model(self):
        return self.info["model_id"]

    def _preflight(self, **kwargs):
        clear_for_launch()
        s = sample()
        require(s, self.ram, self.vram, basalt=self.backend == "basalt")
        if self.guard:
            self.guard(s, "launch")
        return {"action": "exclusive-noop", "ok": True}

    def _owned(self):
        if self.abort:
            raise Busy(self.abort)
        if not self.job or not self.job.owns(listeners().get(PORT)):
            raise Busy("no owned listener")

    def _launch_probe(self, port, path, timeout):
        # Avoid the switcher's 800 ms retry granularity on private lazy starts.
        # Wait for a listener, never send the private key to a polling endpoint.
        if port!=PORT or path!="/health":
            raise Busy("unexpected startup probe")
        if self.quick_ready and self.phase=="launch":
            end=time.monotonic()+min(2.75,timeout,remaining())
            while True:
                left=min(end-time.monotonic(),remaining())
                if (left<=0 or self.abort is not None or self.cancel.is_set() or self.done.is_set()
                        or self.job is None or self.job.proc is None or self.job.proc.poll() is not None):
                    raise Busy("startup not available")
                active=listeners()
                if 8080 in active:
                    raise Busy("legacy listener at startup")
                if PORT in active:
                    if not self.job.owns(active[PORT]):
                        raise Busy("foreign startup listener")
                    break
                self.cancel.wait(min(left,.075))
            self._admit()
            timeout=min(timeout,end-time.monotonic())
            if timeout<=0:
                raise Busy("startup elapsed")
        # self.request checks ownership again immediately before transmitting.
        return self.request(path,timeout=timeout)

    def check_available(self):
        heartbeat(start=True)
        self.driver.check()
        self._owned()
        if 8080 in listeners() or (BASE / "state/switching.lock").exists():
            raise Busy("legacy engine became active")
        if self.guard:
            self.guard(sample(), "before_turn")

    def request(self, route, data=None, timeout=15, stream=False):
        self._owned()
        if not route.startswith("/") or route.startswith("//"):
            raise ValueError("invalid route")
        timeout = min(timeout, max(1, remaining()))
        r = self.http.request("GET" if data is None else "POST", f"http://127.0.0.1:{PORT}{route}",
                              json=data, timeout=(3, timeout), allow_redirects=False, stream=stream)
        if r.status_code != 200:
            msg = r.text[:500]
            r.close()
            raise RuntimeError(f"HTTP {r.status_code} {msg}")
        if stream:
            return r
        with r:
            return r.json()

    def _sample(self):
        s = sample()
        s["phase"] = self.phase
        if not self.telemetry:
            return s
        s["read_bytes"] = {k:d.read_bytes for k,d in psutil.disk_io_counters(perdisk=True).items()}
        p = self.job.proc if self.job else None
        if p and p.poll() is None:
            rss, private = 0, 0
            try:
                root = psutil.Process(p.pid)
                for x in [root] + root.children(recursive=True):
                    try:
                        mem = x.memory_info()
                        rss += mem.rss
                        private += mem.private
                    except psutil.Error:
                        pass
            except psutil.Error:
                pass
            s.update(tree_rss_mib=round(rss/MIB, 2), tree_private_mib=round(private/MIB, 2))
        return s

    def _admit(self):
        if self.abort is not None or self.done.is_set() or (self.cancel is not None and self.cancel.is_set()):
            raise Busy(self.abort or "engine closing")
        self.driver.check()
        heartbeat(start=True)

    def _launch(self, *args, **kwargs):
        # The guard can trip while Popen is creating a suspended child.
        # Serialize assignment/resume and termination, with a second admission.
        with self.launch_lock:
            self._admit()
            return self.job.launch(*args, before_resume=self._admit, **kwargs)

    def _watch(self):
        safety = Safety()
        paging = None
        try:
            paging = Paging()
            sink = (self.path/"samples.jsonl").open("w", encoding="utf-8") if self.telemetry else nullcontext()
            with sink as f:
                while not self.done.is_set():
                    heartbeat()
                    self.driver.check()
                    s = self._sample()
                    if self.rows:
                        s.update(paging.read())
                    if f is None:
                        self.rows[:] = [s]
                    else:
                        self.rows.append(s)
                        f.write(json.dumps(s) + "\n")
                        f.flush()
                    safety.check(s)
                    if remaining() <= 0 or time.monotonic() >= self.active_until:
                        raise Busy("hard deadline")
                    if self.guard:
                        self.guard(s, self.phase)
                    self.done.wait(0.5)
        except Exception as exc:
            self.abort = str(exc)
            self.stop_times["trip_ns"] = time.time_ns()
            with self.launch_lock:
                if self.job and self.job.handle:
                    self.stop_times["terminate_ns"] = time.time_ns()
                    win32job.TerminateJobObject(self.job.handle, 3)
                    self.stop_times["returned_ns"] = time.time_ns()
        finally:
            if paging:
                paging.close()

    def __enter__(self):
        self.path.mkdir(parents=True, exist_ok=False)
        self.held = lease()
        self.held.__enter__()
        try:
            self.driver.arm()
            write(self.path/"before.json", dict(time=stamp(), system=sample(), ram=self.ram, vram=self.vram))
            self._preflight()
            sw = switcher()
            sw.STATE_DIR = self.path
            sw.ACTIVE_STATE_PATH = self.path / "owned.json"
            sw.stop_server = self._preflight
            sw.query_ram = lambda: {"ram_avail_gib": sample()["ram_free_gib"]}
            sw.query_gpu = sample
            if self.quick_ready:
                sw.http_json = self._launch_probe
            else:
                sw.http_json = lambda port, path, timeout: self.request(path, timeout=timeout)
            self.job = Job(background=self.background)
            sw.kill_pid_tree = self.job.terminate_root
            outer = self
            class Launcher:
                def Popen(self, *args, **kwargs):
                    if outer.abort is not None:
                        raise Busy(outer.abort)
                    if outer.backend == "strata":
                        kwargs["env"]["STRATA_API_KEY"] = outer.key
                        kwargs["env"]["STRATA_START_RETRIES"] = "0"
                        if outer.background and outer.cancel is not None:
                            # pythonw has no console to inherit for Strata's own probes.
                            from xq_quiet import service_command
                            args = (service_command(args[0]), *args[1:])
                    else:
                        # The mounted Basalt release can require its own frozen Python environment.
                        if outer.reg.get("basalt_python"):
                            cmd = args[0]
                            if Path(cmd[0]) != Path(outer.reg["basalt_exe"]) or cmd.count("--python") != 1:
                                raise Busy("unexpected Basalt launcher")
                            cmd[cmd.index("--python")+1] = outer.reg["basalt_python"]
                            kwargs["env"].pop("PYTHONPATH", None)
                            kwargs["env"].pop("PYTHONHOME", None)
                            kwargs["env"]["PYTHONNOUSERSITE"] = "1"
                        # Basalt 0.7.1 accepts api-key only as a CLI argument. This ephemeral
                        # backend key is independent of the caller's persistent credential.
                        args[0].extend(["--api-key", outer.key])
                    return outer._launch(*args, **kwargs)

                def __getattr__(self, name):
                    return getattr(subprocess, name)
            sw.subprocess = Launcher()
            self.thread = threading.Thread(target=self._watch, daemon=True)
            self.thread.start()
            source = self.path / "profile.json"
            write(source, self.cfg)
            mem = self.info["memory_requirements"]
            mem.update(min_free_ram_before_launch_gib=self.ram, min_free_vram_before_launch_mib=self.vram)
            launch = sw._switch_mode_locked(self.reg, self.base, self.info, self.backend, source, PORT,
                                            False, self.idle, self.vram, 120)
            self._owned()
            write(self.path/"launch.json", launch)
            self.phase = "ready"
            return self
        except BaseException as exc:
            self.close(str(exc))
            raise

    def close(self, cause=None):
        self.phase = "cleanup"
        self.active_until = float("inf")
        result = dict(cause=cause, abort=self.abort)
        try:
            if self.job and self.job.proc and not self.abort:
                try:
                    if self.backend == "strata" and self.request("/health", timeout=3).get("loaded"):
                        result["unload"] = self.request("/unload?wait=10", {}, timeout=17)
                except Exception as exc:
                    result["unload_error"] = str(exc)
        finally:
            self.done.set()
            try:
                if self.thread:
                    self.thread.join(5)
                    if self.thread.is_alive() and not self.abort:
                        self.abort = "monitor failed to stop"
                with self.launch_lock:
                    if self.job:
                        self.job.close()
                self.http.close()
                if not self.thread or not self.thread.is_alive():
                    try:
                        self.driver.check()
                    except DriverFault as exc:
                        self.abort = self.abort or str(exc)
                    if self.driver.fault:
                        self.driver.save()
                result.update(abort=self.abort, guard_times=self.stop_times, driver_fault=self.driver.fault)
                if self.job and self.job.proc:
                    for _ in range(20):
                        if PORT not in listeners():
                            break
                        time.sleep(.2)
                after = release_sample(self.release_floor if self.job and self.job.proc else 0, result)
                result.update(after=after, time=stamp(), listeners=listeners(), stats=stats(self.rows))
                write(self.path / "finish.json", result)
            finally:
                self.held.__exit__(None, None, None)

    def __exit__(self, kind, exc, tb):
        self.close(str(exc) if exc else None)
        if self.abort and exc is None:
            raise Busy(self.abort)
