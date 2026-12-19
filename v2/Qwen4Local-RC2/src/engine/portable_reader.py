"""Private, opt-in ⑥ camera-free desktop reader. Never change a saved engine profile."""
import ctypes as ct
import hashlib
import os
from pathlib import Path

import psutil

from paths import RUNTIME, arg
from policy import commit_free
from resources import Busy, NVML, require

VERSION = "v5"
READER = RUNTIME/"components"/("sm120-"+VERSION)/"strata-vision.exe"
DIGEST = "b285dca3efa0c386769dc839f3ca8ccda11e8cc19beb4d1cb0065fd1f44923bd"


def verified():
    if READER.resolve()!=READER.absolute() or not READER.is_file() or READER.stat().st_size!=985600:
        return False
    with READER.open("rb") as f:
        return hashlib.file_digest(f,"sha256").hexdigest()==DIGEST


def plugged_in():
    b=psutil.sensors_battery()
    return b is not None and b.power_plugged is True


def supported_card():
    # This machine has one NVIDIA adapter. The reader independently checks device 0.
    monitor=NVML()
    try:
        name=ct.create_string_buffer(128)
        count=ct.c_uint()
        if (monitor.lib.nvmlDeviceGetCount_v2(ct.byref(count)) or count.value!=1
                or monitor.lib.nvmlDeviceGetName(monitor.gpu,name,len(name))):
            return False
        return b"RTX 5060 Laptop" in name.value
    finally:
        monitor.lib.nvmlShutdown()


def try_reader(launch,stats):
    """Cold 8K image session only. Select the shipped reader if a check fails."""
    try:
        require(stats,18.5,6450,basalt=True,max_temp=65,max_gpu=30,max_cpu=40)
        v=launch["vision"]
        for source in (os.environ, launch.get("env",{}), v.get("env",{})):
            if any(k.upper().startswith(("STRATA_VIT_","STRATA_FORCE_ISA")) for k in source):
                return False
        if (stats["vram_total_mib"]!=8151 or not plugged_in() or commit_free()<22
                or v["gpu"] or v["threads"]!=4 or v["max_tokens"]!=512 or not v["elastic"]
                or arg(launch,"--max-context")!="8192" or arg(launch,"--pool-workers")!="4"
                or arg(launch,"--vram-reserve-mib")!="3130" or not supported_card() or not verified()):
            return False
        for key,name,length,mtime in (
            ("model","trunk40-GSQ-RCO-IQ3_XXS.gguf",15051128128,1796658503023192900),
            ("mmproj","mmproj-BF16.gguf",902822144,1796642946233773500)):
            p=Path(v[key])
            s=p.stat()
            if p.name!=name or (s.st_size,s.st_mtime_ns)!=(length,mtime):
                return False
        v.update(cpu_exe=v["exe"],exe=str(READER),gpu=True)
        return True
    except (Busy,KeyError,OSError,RuntimeError,AttributeError,ValueError,TypeError,psutil.Error):
        return False


def check_reader(stats,phase):
    if phase=="cleanup":
        return
    if not plugged_in() or commit_free()<7:
        raise Busy("desktop reader power or commit")
    require(stats,3.5,2304,basalt=True,max_temp=78)
    if phase=="before_turn" and (stats["vram_free_mib"]<2750 or not verified()):
        raise Busy("desktop reader unavailable")
