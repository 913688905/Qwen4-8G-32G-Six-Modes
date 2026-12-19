"""Start from the corresponding frozen profile. Compare actual startup with requested settings."""
import re
from pathlib import Path

from catalog import PUBLIC, candidate
from measure import tail
from paths import arg, profile, read, set_arg, write
from profiles import enable_vision

RESERVE={"1":896,"2":896,"3":448,"4":1152,"5":448}
EXPERT_CAP={"light":7,"lean":6}
TIERS=("main","light","lean","desk","stream")


def build(mode, window, vision, tier="main"):
    if (mode not in RESERVE or window not in (128,512) or type(vision)!=bool
            or tier not in TIERS or tier in ("desk","stream") and mode not in ("2","4")
            or tier=="stream" and window!=512):
        raise ValueError("unknown matrix cell")
    c=candidate(mode)
    c.capacity=window*1024
    cfg=c.cfg=profile(PUBLIC[mode])
    if c.backend=="strata":
        if vision:
            enable_vision(cfg)
        else:
            cfg.pop("vision",None)
        # 512K keeps INT8 and IQ unchanged. Allocate more host RAM to the streaming KV.
        resident=({128:11.5,512:6.5} if tier=="main" else
                  {128:10,512:5.5} if tier=="light" else {128:8,512:4})
        set_arg(cfg,"--resident-budget-gib",resident[window])
        set_arg(cfg,"--max-context",c.capacity)
        set_arg(cfg,"--vram-reserve-mib",RESERVE[mode])
        if mode=="3":
            set_arg({"args":cfg.setdefault("user_args",[])},"--draft-conf","0.5")
        if window==512:
            cfg["env"].update(STRATA_RESIDENT_PIN="0",STRATA_SSD_KEEPALIVE="0")
        if (arg(cfg,"--kv")!="int8" or arg(cfg,"--kv-resident")!="20480"
                or ("IQ4_XS" if mode=="5" else "IQ3_XXS") not in arg(cfg,"--native")):
            raise ValueError("model or KV mismatch")
    else:
        if vision:
            cfg["models"][0]["vision"]="dynamic"
        else:
            cfg["models"][0].pop("vision",None)
        cfg["engine"].update({"max-context":c.capacity, "vram-reserve-mib":RESERVE[mode],
                              "ram-reserve-mib":1024})
        if mode=="4":
            cfg["engine"]["spec"]=8  # 12/16 high-throughput candidate; HB9 used 5
        if tier in ("desk","stream"):
            # Larger automatic model + file cache floor for desktop use. No unbounded manual pool.
            cfg["engine"].pop("resident-budget-gib",None)
            cfg["engine"]["ram-reserve-mib"]=4096
            if tier=="stream":
                # For this 8 GiB adapter a 524288 request otherwise exposes an elastic cap of 162048/185088.
                cfg["engine"]["kv-resident"]=20480
            c.ram=20.0
        elif tier!="main":
            # A separate 7/6 GiB expert variant. The uncapped 4 profile still requires 21 GiB.
            # Five runs with active inference used 8.95..9.36 GiB outside the RAM copy.
            # Budget 9.5 GiB for that component + 7 GiB pool + 3.5 GiB free at entry.
            cfg["engine"]["resident-budget-gib"]=EXPERT_CAP[tier]
            c.ram=20.0
        if cfg["engine"]["kv"]!="int8" or "NVFP4" not in cfg["models"][0]["model"]:
            raise ValueError("model or KV mismatch")
    return c


def trim_vision(c):
    from kit_trials import digest
    stripped={**c.cfg}
    if c.backend=="strata":
        stripped.pop("vision",None)
    else:
        stripped["models"]=[{k:v for k,v in x.items() if k!="vision"} for x in stripped["models"]]
    return digest(stripped)


def fixed_stream_limit(record,log,cap):
    """Basalt reports null ceiling only for nonelastic storage. Require proof of the allocated slot too."""
    context=record["context"]
    if (cap!=524288 or record.get("loaded") is not True or "elastic_kv_ceiling" not in context
            or context["elastic_kv_ceiling"] is not None or context.get("native")!=cap
            or context.get("max_positions")!=cap or record.get("cache_max_tokens")!=cap
            or not re.search(r"\bkv=int8 ctx=524288\b[^\n]*\bkv-resident=20480\b",log)
            or not re.search(r"\[server\]\s+kv\s+[^\n]*\bslots=1x524288\b",log)):
        raise ValueError("unverified fixed INT8 streaming slot")
    return cap


def actual_limit(e):
    cap=e.info["max_context"]
    if e.backend=="basalt":
        record=e.request("/v1/status",timeout=12)
        context=record["context"]
        n=context.get("elastic_kv_ceiling")
        if getattr(e,"cfg",{}).get("engine",{}).get("kv-resident")==20480:
            with e.engine_log.open(encoding="utf-8",errors="replace") as log:
                return fixed_stream_limit(record,log.read(1_048_576),cap)
        if type(n)!=int or n<=0:
            raise ValueError("unreported KV limit")
        return min(cap,n)
    return cap


def desktop_plan(log,vision,*,mode=None,capacity=None):
    """Check the recorded automatic allocation, including what is left for the OS.

    Turning vision off returns its host buffers. Basalt can then retain more experts
    while maintaining the very same 4096 MiB system reservation.
    """
    found=re.search(r"floor ([\d.]+) GiB \(([\d.]+) file cache\) of ([\d.]+) GiB free, "
                    r"([\d.]+) GiB experts on SSD, RAM copy target ([\d.]+) GiB",log)
    if not found:
        return False
    floor,cache,free,ssd,target=map(float,found.groups())
    if floor<max(6.0,4+cache+1.5) or target<=0:
        return False
    gap=free-floor-target
    if cache>=1.5 and target<=(8.5 if vision else 9.5) and abs(gap)<=.16:
        return True
    # On 2/128K a larger pool replaces disk experts and shrinks file cache
    # (about half the *remaining* SSD pool). Check the complete allocation
    # against the observed 13.8 GiB pool, including rounding to a tenth.
    return (mode=="2" and capacity==131072 and vision and free>=18.0
            and abs(target+ssd-13.8)<=.11 and abs(cache-min(4,ssd*.5))<=.11
            and 6.0<=floor-cache<=6.6 and gap>=-.16 and (gap<=.16 or ssd==0))


def verify_boot(e,c,mode,vision,start,*,mixed=False):
    runtime=read(e.path/f"runtime_{c.base}_18080.json")
    log=tail(e.engine_log)
    cap=c.capacity
    if mixed and (mode!="5" or c.backend!="strata" or cap!=524288 or vision is not True
                  or arg(c.cfg,"--vram-reserve-mib")!="1280" or "IQ4_XS" not in arg(c.cfg,"--native")):
        raise ValueError("unexpected mixed diagnostic profile")
    reserve=1280 if mixed else RESERVE[mode]
    proof=dict(key=c.key,mode=mode,vision=vision,window=cap,requested=reserve,
               paired_config=trim_vision(c),startup=start)
    if c.backend=="strata":
        line=next((s for s in log.splitlines() if "engine started:" in s),"")
        flags=line.split()
        def actual(key):
            if flags.count(key)!=1:
                raise ValueError("missing or duplicated "+key)
            return flags[flags.index(key)+1]
        if (int(actual("--max-context"))!=cap or start.get("kv_max_cells")!=cap
                or actual("--kv")!="int8" or int(actual("--vram-reserve-mib"))!=reserve
                or float(actual("--resident-budget-gib"))!=float(arg(c.cfg,"--resident-budget-gib"))
                or actual("--native")!=arg(c.cfg,"--native") or actual("--pack")!=arg(c.cfg,"--pack")
                or actual("--spec")!=arg(c.cfg,"--spec") or ("--vision" in flags)!=vision
                or (mode=="3" and actual("--draft-conf")!="0.5")
                or int(actual("--pool-workers"))!=int(arg(c.cfg,"--pool-workers"))
                or bool(runtime.get("vision"))!=vision
                or ("DFlash2 drafter on" if mode=="3" else "MTP windows up to") not in log):
            raise ValueError("Strata effective configuration changed")
        proof.update(model=Path(actual("--native")).name,spec=actual("--spec"),
                     draft="DFlash2" if mode=="3" else "MTP",draft_conf=actual("--draft-conf") if mode=="3" else None,
                     resident_gib=float(actual("--resident-budget-gib")),kv=actual("--kv"),
                     pilot_cells=start["kv_max_cells"],pin=c.cfg["env"].get("STRATA_RESIDENT_PIN"))
    else:
        line=next((s for s in log.splitlines() if " kv=" in s and " ctx=" in s),"")
        fields=dict(re.findall(r"([\w-]+)=([^\s]+)",line))
        eng=c.cfg["engine"]
        model=c.cfg["models"][0]
        if (fields.get("kv")!="int8" or fields.get("ctx")!=str(cap)
                or fields.get("reserve")!=str(RESERVE[mode])+"MiB"
                or fields.get("ram-reserve")!=str(eng["ram-reserve-mib"])+"MiB"
                or fields.get("drafter")!=eng["drafter"] or fields.get("spec")!=str(eng["spec"])
                or fields.get("pool")!=str(eng["pool-workers"])
                or runtime["models"][0]["model"]!=model["model"] or model["alias"] not in line
                or bool(runtime["models"][0].get("vision"))!=vision
                or f"loaded, ctx={cap} images={'on' if vision else 'off'}" not in log):
            raise ValueError("Basalt effective configuration changed")
        plan=re.search(r"RAM copy target ([\d.]+) GiB",log)
        target=float(plan[1]) if plan else None
        floor=re.search(r"floor ([\d.]+) GiB \(([\d.]+) file cache\)",log)
        resident=eng.get("kv-resident")
        if resident!=runtime["engine"].get("kv-resident") or (resident is not None and
                fields.get("kv-resident")!=str(resident)):
            raise ValueError("Basalt KV location not confirmed")
        if eng["ram-reserve-mib"]==4096 and not desktop_plan(log,vision,mode=mode,capacity=cap):
            raise ValueError("insufficient desktop reserve")
        if "resident-budget-gib" in eng and (
                runtime["engine"].get("resident-budget-gib")!=eng["resident-budget-gib"]
                or target is None or target>eng["resident-budget-gib"]+.06):
            raise ValueError("Basalt resident cap unverified")
        proof.update(model=Path(model["model"]).name,kv="int8",draft=eng["drafter"],spec=eng["spec"],
                     copy_target_gib=target,kv_resident=resident,
                     auto_floor_gib=float(floor[1]) if floor else None,
                     file_cache_gib=float(floor[2]) if floor else None,
                     ram_reserve=eng["ram-reserve-mib"],resident_gib=eng.get("resident-budget-gib"),
                     lines=[s for s in log.splitlines() if s.startswith("[server]") and
                            any(w in s for w in (" kv ","ram-experts=","floor "," images=","SSD ("," kv="))][:14])
    proof["effective_limit"]=actual_limit(e)
    write(e.path/"verified.json",proof)
    return proof
