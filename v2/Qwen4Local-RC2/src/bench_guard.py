"""One bounded benchmark window. No persistent change to the Windows power plan."""
import argparse
import ctypes as ct
import json
import os
import queue
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

import psutil
import win32file
import win32pdh as pdh

from paths import stamp, write
from resources import Busy, NVML, Paging, Safety, sample
from driver_guard import DriverFault, SystemGuard

CONTINUOUS, SYSTEM, DISPLAY = 0x80000000, 1, 2
REQUIRED = SYSTEM | DISPLAY
ZONES = (r"\_TZ.TZ00", r"\_SB.ECTZ")


class TelemetryLost(Busy):
    """Latch inference off while the bounded power monitor remains observable."""


def on_ac():
    # The first byte of SYSTEM_POWER_STATUS is ACLineStatus (255 = unknown).
    # Read it separately from NVML, including when the sensor worker is wedged.
    state = (ct.c_ubyte * 12)()
    return bool(ct.windll.kernel32.GetSystemPowerStatus(ct.byref(state))) and state[0] == 1


def idle_ms():
    info = (ct.c_uint32 * 2)(8, 0)  # LASTINPUTINFO, current interactive session
    if ct.windll.user32.GetLastInputInfo(ct.byref(info)):
        return (ct.windll.kernel32.GetTickCount() - info[1]) & 0xffffffff
    return None


def api():
    fn = ct.WinDLL("kernel32", use_last_error=True).SetThreadExecutionState
    fn.argtypes = [ct.c_uint]
    fn.restype = ct.c_uint
    return fn


@contextmanager
def awake(log, fn=None):
    fn = fn or api()
    before = fn(CONTINUOUS | REQUIRED)
    if not before:
        raise OSError("Windows denied system request")
    log.update(thread=threading.get_native_id(), previous=before, acquired=stamp())
    try:
        def renew():
            held = fn(CONTINUOUS | REQUIRED)
            if (held & REQUIRED) != REQUIRED:
                raise Busy("execution state was lost")
            log.update(held=held)
        renew()
        yield renew
    finally:
        log.update(release_thread=threading.get_native_id(), release_at=stamp(),
                   released_from=fn(CONTINUOUS | (before & 0x43)))
        if not log["released_from"]:
            raise OSError("cannot clear system request")


def local_zones():
    query = pdh.OpenQuery()
    counters = {}
    for name in ZONES:
        try:
            counters[name] = pdh.AddEnglishCounter(
                query, rf"\Thermal Zone Information({name})\High Precision Temperature")
        except pdh.error:
            pass
    return query, counters


def temperatures(query, counters):
    # ACPI zones, not an assumed CPU package temperature. Counter units are tenths of kelvin.
    values = {}
    if counters:
        try:
            pdh.CollectQueryData(query)
        except pdh.error:
            return values
        for name, c in counters.items():
            try:
                n = pdh.GetFormattedCounterValue(c, pdh.PDH_FMT_DOUBLE)[1]
                if 2532 < n < 4000:
                    values[name] = round(n / 10 - 273.15, 1)
            except pdh.error:
                pass
    return values


def sensors(stop, channel):
    paging, q = None, None
    try:
        paging = Paging()
        q, counters = local_zones()
        monitor = NVML()
        reasons = getattr(monitor.lib, "nvmlDeviceGetCurrentClocksEventReasons", None)
        while not stop.is_set():
            try:
                stage = "battery"
                battery = psutil.sensors_battery()
                stage = "gpu/memory"
                row = sample()
                stage = "paging/thermal"
                row.update(paging.read(), zones_c=temperatures(q, counters),
                           ac=battery.power_plugged if battery else None,
                           battery_pct=battery.percent if battery else None)
                stage = "clock events"
                mask = ct.c_ulonglong()
                ok = reasons and not reasons(monitor.gpu, ct.byref(mask))
                row["nvml_clock_events"] = mask.value if ok else None
                channel.put(row)
            except Exception as exc:
                channel.put(dict(unix=time.time(), error=type(exc).__name__, stage=stage,
                                 detail=str(exc)[:160]))
            stop.wait(1)
    except Exception as exc:
        channel.put(dict(unix=time.time(), error=type(exc).__name__, stage="sensor init",
                         detail=str(exc)[:160], fatal=True))
    finally:
        if paging is not None:
            paging.close()
        if q is not None:
            pdh.CloseQuery(q)


class Interlock:
    def __init__(self):
        self.offline = self.missing = self.hot = 0
        self.safety = Safety()

    def check(self, row):
        if row.get("error"):
            self.missing += 1
            if self.missing >= 3 or row.get("fatal"):
                raise TelemetryLost("sensors unavailable")
            return False
        self.missing = 0
        self.offline = 0 if row.get("ac") is True else self.offline + 1
        if self.offline >= 3:
            raise Busy("AC supply lost or unknown")
        z = max(row.get("zones_c", {}).values(), default=0)
        self.hot = self.hot + 1 if z >= 93 else 0
        if z >= 99 or self.hot >= 4 or row["gpu_temp_c"] >= 85:
            raise Busy("thermal guard")
        self.safety.check(row)
        return row.get("ac") is True


def live_read(path, *, metrics=None):
    """Briefly tolerate transient sharing violations, never a stale or missing heartbeat."""
    if metrics is not None:
        metrics.update(hb_retries=0,hb_sleep_ms=0.0)
    for delay in (.05,.075,.1,None):
        try:
            return _read_shared(path)
        except (OSError,win32file.error,json.JSONDecodeError) as exc:
            if delay is None or (not isinstance(exc,(PermissionError,json.JSONDecodeError))
                                 and getattr(exc,"winerror",None) not in (5,32,33)):
                raise
            if metrics is not None:
                begin=time.perf_counter()
            time.sleep(delay)
            if metrics is not None:
                metrics["hb_retries"]+=1
                metrics["hb_sleep_ms"]+=round((time.perf_counter()-begin)*1000,4)


def _read_shared(path):
    # The monitor atomically replaces live.json. Do not hold a delete-denying handle.
    handle = win32file.CreateFile(str(path), win32file.GENERIC_READ, 7, None,
                                  win32file.OPEN_EXISTING, win32file.FILE_ATTRIBUTE_NORMAL, None)
    try:
        return json.loads(win32file.ReadFile(handle, 8192)[1])
    finally:
        handle.Close()


def heartbeat(directory=None, *, start=False, metrics=None):
    name = directory or os.environ.get("QW4_BENCH_GUARD")
    if not name:
        return
    root = Path(name)
    try:
        if metrics is None:
            state = live_read(root/"live.json")
        else:
            begin=time.perf_counter()
            state = live_read(root/"live.json",metrics=metrics)
            metrics["hb_read_ms"]=round((time.perf_counter()-begin)*1000,4)
        lag = time.time() - state["unix"]
        if metrics is not None:
            begin=time.perf_counter()
        if (not state["active"] or (root/"STOP").exists() or not -1 <= lag < 6
                or (start and not state["ac"])):
            raise Busy("benchmark power guard offline")
        if metrics is not None:
            metrics["hb_stop_ms"]=round((time.perf_counter()-begin)*1000,4)
            begin=time.perf_counter()
        if not psutil.pid_exists(state["pid"]):
            raise Busy("benchmark power guard offline")
        if metrics is not None:
            metrics["hb_pid_ms"]=round((time.perf_counter()-begin)*1000,4)
    except (OSError, win32file.error, ValueError, KeyError, TypeError) as exc:
        raise Busy("missing benchmark heartbeat") from exc


def guard(root, until, *, marker=None, source=sensors, fn=None, ac=on_ac, observe=False):
    end = datetime.fromisoformat(until)
    if not end.tzinfo or end.timestamp() <= time.time():
        raise ValueError("expected future deadline with timezone")
    budget = time.monotonic() + (end.timestamp() - time.time())
    root.mkdir(parents=True, exist_ok=False)
    status = dict(pid=os.getpid(), until=until, start=stamp(), observe=observe)
    stop = threading.Event()
    channel = queue.Queue()
    worker = threading.Thread(target=source, args=(stop, channel), daemon=True)
    lock = Interlock()
    driver = SystemGuard()
    def disarm(reason):
        stop.set()
        status.update(disarmed=stamp(), fault=reason)
        write(root/"live.json", dict(active=False, unix=time.time(), pid=os.getpid(), fault=reason))
        write(root/"disarmed.json", status)

    try:
        if not ac():
            raise Busy("AC supply lost or unknown")
        driver.arm()
        with (awake(status, fn) as renew,
              (root/"sensors.jsonl").open("x", encoding="utf-8") as stream,
              (root/"awake.jsonl").open("x", encoding="utf-8") as power):
            worker.start()
            last = time.monotonic()
            next_check = last
            while time.time() < end.timestamp() and time.monotonic() < budget:
                if (root/"STOP").exists() or (marker and not marker.is_file()):
                    status["reason"] = "stop" if (root/"STOP").exists() else "turn ended"
                    break
                now = time.monotonic()
                if now >= next_check:
                    if not ac():
                        raise Busy("AC supply lost or unknown")
                    renew()
                    if not stop.is_set():
                        try:
                            driver.check()
                        except DriverFault as exc:
                            status["driver_fault"] = driver.fault
                            disarm(str(exc))
                    power.write(json.dumps(dict(unix=time.time(), mono=now, idle_ms=idle_ms(),
                                                ac=True, held=status["held"],
                                                fault=status.get("fault"))) + "\n")
                    power.flush()
                    next_check = now + 1
                if stop.is_set():
                    time.sleep(.2)
                    continue
                if now - last > 5:
                    disarm("sensor worker stalled")
                    continue
                try:
                    s = channel.get(timeout=max(0, min(.25, next_check - time.monotonic())))
                except queue.Empty:
                    continue
                last = time.monotonic()
                stream.write(json.dumps(s, ensure_ascii=False) + "\n")
                stream.flush()
                try:
                    live = lock.check(s)
                except TelemetryLost as exc:
                    disarm(str(exc))
                    continue
                write(root/"live.json", dict(**s, active=live and not observe, pid=status["pid"],
                                             held=status["held"]))
                if live and not observe and "first" not in status:
                    status["first"] = stamp()
                    write(root/"started.json", status)
            else:
                status["reason"] = "deadline"
    except BaseException as exc:
        status["error"] = str(exc)
        raise
    finally:
        stop.set()
        write(root/"live.json", dict(active=False, unix=time.time(), pid=os.getpid()))
        write(root/"closed.json", dict(**status, end=stamp()))
        if worker.is_alive():
            worker.join(1.5)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("root", type=Path)
    ap.add_argument("deadline")
    ap.add_argument("--marker", type=Path)
    ap.add_argument("--observe", action="store_true", help="record power and sensors without enabling inference")
    opts = ap.parse_args()
    guard(opts.root, opts.deadline, marker=opts.marker, observe=opts.observe)
