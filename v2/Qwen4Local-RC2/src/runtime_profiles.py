"""Six public serving profiles. The numbered modes never change precision to fit a request."""
from catalog import BASALT, BASALT_MAX, EXTREME, PUBLIC, candidate
from live_profiles import build
from paths import arg, set_arg
from resources import Busy, require

SMALL, LARGE = 131072, 524288
NUMBERS = {key: number for number, key in PUBLIC.items() if number != "6"}


def serving_profile(target, cap, *, matched=False, dedicated=False, human_12=False, standard_896=False):
    mode = NUMBERS[target]
    if cap == LARGE:
        c = build(mode,512,True,"stream" if target in (BASALT, BASALT_MAX) else "main")
        c.ram = max(20.0,c.ram)
    elif cap == SMALL:
        if mode in ("1","2"):
            c = candidate(mode)
            if mode == "1" and matched and standard_896:
                set_arg(c.cfg,"--vram-reserve-mib",896)
                c.ram,c.vram=22.0,7450
        elif mode == "3":
            c = build(mode,128,True)
            c.ram = max(18.0,c.ram)
            if matched:
                set_arg(c.cfg,"--vram-reserve-mib",320)
                c.vram = max(c.vram,7450)
        elif mode == "4":
            c = build(mode,128,True,"desk")
            c.cfg["engine"]["spec"] = 5
            if matched and dedicated:
                c.cfg["engine"]["vram-reserve-mib"]=320
                c.ram,c.vram=22.6,7550
        else:
            c = build("5",128,True)
            if matched and human_12:
                set_arg(c.cfg,"--resident-budget-gib",12)
                c.ram=max(c.ram,23.0)
    else:
        raise ValueError("unsupported window")
    if c.key != target or c.capacity != cap:
        raise ValueError("serving profile drift")
    return c


def allocation(c):
    if c.backend=="basalt":
        flags=c.cfg["engine"]
        return int(flags["vram-reserve-mib"]),int(flags["pool-workers"])
    return int(arg(c.cfg,"--vram-reserve-mib") or 0),int(arg(c.cfg,"--pool-workers") or 0)


def is_dedicated(c):
    return bool(c and c.key==BASALT_MAX and c.capacity==SMALL and allocation(c)[0]==320)


class DedicatedBusy(Busy):
    """The narrow GPU margin was lost. Subsequent requests use the ordinary profile."""


def memory_guard(c):
    """During inference a GPU can be busy with our own work. Keep real free-memory floors."""
    extreme = c.key in (EXTREME,BASALT_MAX)
    def guard(s, phase):
        if phase != "cleanup":
            require(s, 2.2 if extreme else 3.75, 300 if extreme else 650, max_temp=81)
            if s.get("committed_pct",0)>90:
                raise Busy("Windows commit pressure")
    return guard
