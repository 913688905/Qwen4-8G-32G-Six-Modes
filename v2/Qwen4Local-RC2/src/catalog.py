"""Six public modes. Only immutable local source profiles are ever cloned."""
import hashlib
import json
from dataclasses import dataclass

from basalt_release import BMANIFESTS, RUNTIME_VERSION

from paths import REG, arg, profile, set_arg
from portable_limits import ENGINE_RAM_GIB, VRAM_32K_MIB, VRAM_MIB
from profiles import STRATA_STD, enable_vision, portable

PORTABLE = "6_portable"
HUMAN = "6_human_q4"     # Installed filename, retained for compatibility. Public short mode 5.
LONG = "5b_ctx_512k"
XL = "5_ctx_1m"
EXTREME = "3_ext_strata"
BASALT = "2_std_basalt"
BASALT_MAX = "4_ext_basalt"
PUBLIC = {"1":STRATA_STD,"2":BASALT,"3":EXTREME,"4":BASALT_MAX,"5":HUMAN,"6":PORTABLE}
WINDOWS = (4096,8192,16384,32768)


@dataclass
class Candidate:
    key: str
    base: str
    cfg: dict
    ram: float
    vram: int
    capacity: int

    @property
    def launch_id(self):
        # Hash the complete, unmodified source before adding per-session paths.
        # An image's extra entry RAM requirement is a guard, not a new model.
        release = BMANIFESTS[RUNTIME_VERSION] if self.backend == "basalt" else REG["strata_terminal_root"]
        value = [self.key, self.base, self.capacity, self.backend, release, self.cfg]
        return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    @property
    def backend(self):
        return REG["modes"][self.base]["engine"]


def candidate(key,window=32768):
    name=PUBLIC.get(key,key)
    if name==PORTABLE:
        cfg=portable(context=window,reserve=3050 if window==32768 else 3130,mtp=0,hc_q8=False)
        return Candidate(name, STRATA_STD, cfg, ENGINE_RAM_GIB,
                         VRAM_32K_MIB if window == 32768 else VRAM_MIB, window)
    if name not in REG["modes"]:
        raise ValueError("unknown local mode")
    meta=REG["modes"][name]
    mem=meta["memory_requirements"]
    ram,vram=mem["min_free_ram_before_launch_gib"],mem["min_free_vram_before_launch_mib"]
    cfg=profile(name)
    if meta["engine"]=="strata":
        enable_vision(cfg)
        if name==STRATA_STD:
            set_arg(cfg,"--vram-reserve-mib",1792)
            set_arg(cfg,"--conversation-cache-mib",256)
            set_arg(cfg,"--prompt-cache",2)
            cfg["env"].update(STRATA_RESIDENT_PIN="0",STRATA_SSD_KEEPALIVE="0")
            ram=18
        if name==LONG:
            set_arg(cfg,"--resident-budget-gib",9.5)
            ram=20
    if name==BASALT:
        cfg["engine"].update({"vram-reserve-mib":1664,"ram-reserve-mib":3584,
                              "checkpoint-pool-mib":256,"pool-workers":8})
    return Candidate(name,name,cfg,ram,vram,meta["max_context"])
