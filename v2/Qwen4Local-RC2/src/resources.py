"""Lightweight native NVML and Windows system sampling. No helper process per sample."""
import ctypes as ct
import threading
import time

import psutil
import win32pdh as pdh

from paths import GIB, MIB


class Busy(RuntimeError):
    pass


class Paging:
    """Page input includes mapped file reads. A first cold load alone is not thrashing."""
    def __init__(self):
        self.query = pdh.OpenQuery()
        self.counters = [pdh.AddEnglishCounter(self.query, "\\Memory\\"+name) for name in
                         ("Pages Input/sec", "Pages Output/sec", "% Committed Bytes In Use")]
        pdh.CollectQueryData(self.query)

    def read(self):
        pdh.CollectQueryData(self.query)
        inp, out, commit = [pdh.GetFormattedCounterValue(c, pdh.PDH_FMT_DOUBLE)[1] for c in self.counters]
        return dict(pages_in_s=round(inp, 1), pages_out_s=round(out, 1), committed_pct=round(commit, 1))

    def close(self):
        pdh.CloseQuery(self.query)


class Safety:
    def __init__(self):
        self.low = self.paging = 0

    def check(self, s):
        self.low = self.low+1 if s["ram_free_gib"] < 1.5 else 0
        churn = (s["ram_free_gib"] < 3 and s.get("pages_in_s", 0) > 2048
                 and s.get("pages_out_s", 0) > 2048)
        self.paging = self.paging+1 if churn else 0
        if self.low >= 6 or s["ram_free_gib"] < .8 or s["gpu_temp_c"] >= 87:
            raise Busy("memory or temperature protection")
        if self.paging >= 10 or s.get("committed_pct", 0) >= 95:
            raise Busy("commit limit or sustained memory pressure")


class Memory(ct.Structure):
    _fields_ = [("version", ct.c_uint)] + [(n, ct.c_ulonglong) for n in ("total", "reserved", "free", "used")]


class Utilization(ct.Structure):
    _fields_ = [("gpu", ct.c_uint), ("memory", ct.c_uint)]


class NVML:
    def __init__(self):
        self.lib = ct.WinDLL("nvml.dll")
        self.gpu = ct.c_void_p()
        if self.lib.nvmlInit_v2() or self.lib.nvmlDeviceGetHandleByIndex_v2(0, ct.byref(self.gpu)):
            raise Busy("NVML unavailable")

    def read(self):
        m, u = Memory(), Utilization()
        t, p = ct.c_uint(), ct.c_uint()
        major, minor = ct.c_int(), ct.c_int()
        m.version = ct.sizeof(Memory) | (2 << 24)
        if (self.lib.nvmlDeviceGetMemoryInfo_v2(self.gpu, ct.byref(m))
                or self.lib.nvmlDeviceGetUtilizationRates(self.gpu, ct.byref(u))
                or self.lib.nvmlDeviceGetTemperature(self.gpu, 0, ct.byref(t))
                or self.lib.nvmlDeviceGetCudaComputeCapability(self.gpu, ct.byref(major), ct.byref(minor))):
            raise Busy("GPU telemetry unavailable")
        power = None if self.lib.nvmlDeviceGetPowerUsage(self.gpu, ct.byref(p)) else round(p.value / 1000, 2)
        return dict(vram_free_mib=m.free//MIB, vram_used_mib=m.used//MIB, vram_total_mib=m.total//MIB,
                    vram_reserved_mib=m.reserved//MIB,
                    gpu_pct=u.gpu, gpu_temp_c=t.value, gpu_w=power, sm=major.value*10+minor.value)


_lock = threading.Lock()
_monitor = None


def sample():
    global _monitor
    with _lock:
        if _monitor is None:
            _monitor = NVML()
        gpu = _monitor.read()
    avail = psutil.virtual_memory().available
    swap = psutil.swap_memory()
    return dict(unix=round(time.time(), 3), ram_free_gib=round(avail / GIB, 4),
                swap_used_gib=round(swap.used/GIB, 3), cpu_pct=psutil.cpu_percent(), **gpu)


def require(current, ram, vram, *, basalt=False, max_gpu=None, max_cpu=None, max_temp=82):
    for metric, threshold in (("ram_free_gib", ram), ("vram_free_mib", vram)):
        if current.get(metric) is None or current[metric] < threshold:
            raise Busy(f"{metric}={current.get(metric)} < {threshold}")
    for metric, limit in (("gpu_pct", max_gpu), ("cpu_pct", max_cpu), ("gpu_temp_c", max_temp)):
        if limit is not None and (current.get(metric) is None or current[metric] >= limit):
            raise Busy(f"{metric}={current.get(metric)} >= {limit}")
    if basalt and current.get("sm") != 120:
        raise Busy("Basalt profile requires sm_120")


def stats(rows):
    if not rows:
        return {}
    report = dict(samples=len(rows), duration_s=round(rows[-1]["unix"]-rows[0]["unix"], 3))
    if "read_bytes" in rows[0] and "read_bytes" in rows[-1]:
        report["all_process_disk_read_mib"] = {
            k: round((rows[-1]["read_bytes"][k] - n)/MIB, 2) for k,n in rows[0]["read_bytes"].items()
            if k in rows[-1]["read_bytes"]}
    for key, fn in (("ram_free_gib", min), ("vram_free_mib", min), ("vram_used_mib", max),
                    ("gpu_temp_c", max), ("gpu_w", max), ("gpu_pct", max), ("cpu_pct", max),
                    ("swap_used_gib", max), ("tree_rss_mib", max), ("tree_private_mib", max),
                    ("pages_in_s", max), ("pages_out_s", max), ("committed_pct", max)):
        values = [s[key] for s in rows if s.get(key) is not None]
        if values:
            report[fn.__name__+"_"+key] = fn(values)
    return report
