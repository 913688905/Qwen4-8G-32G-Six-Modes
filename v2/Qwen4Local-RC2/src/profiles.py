"""Read-only installed profiles and isolated experimental variants."""
from pathlib import Path
from paths import arg, profile, set_arg

STRATA_STD = "1_std_strata"


def enable_vision(cfg, *, tokens=512, threads=4):
    """Elastic CPU encoder, using the Qwen4 vocabulary and the local BF16 projector."""
    directory = Path(arg(cfg, "--ple-gguf")).parent
    files = dict(exe=Path(cfg["exe"]).with_name("strata-vision.exe"),
                 model=Path(arg(cfg, "--native")), mmproj=directory/"mmproj-BF16.gguf")
    if any(not x.is_file() for x in files.values()):
        raise FileNotFoundError("Qwen4 vision components missing")
    cfg["vision"] = dict(**{k:str(p) for k,p in files.items()}, gpu=False, elastic=True,
                         threads=threads, max_tokens=tokens, elastic_idle_s=12)
    return cfg


def portable(*, context=32768, budget=11.5, reserve=2550, slots=384, prefill="auto", workers=4,
             checkpoints=1, vision=True, mtp=2, pin=False, hc_q8=None, row_cache=131072):
    """Keep the full IQ3 model, exact PLE lookup and INT8 KV in every variant."""
    if context not in (4096,8192,16384,32768):
        raise ValueError("unsupported portable context")
    cfg = profile(STRATA_STD)
    for k,v in {"--max-context":context, "--kv":"int8", "--kv-resident":20480 if context>20480 else None,
                "--conversation-cache-mib":0, "--prompt-cache":checkpoints, "--prefill":prefill,
                "--resident-budget-gib":budget, "--vram-reserve-mib":reserve, "--pool-workers":workers,
                "--expert-cache":slots, "--spec":mtp or 2, "--suffix-draft":None, "--ple-row-cache":row_cache}.items():
        set_arg(cfg,k,v)
    if mtp == 0:
        cfg.pop("qwen4_mtp",None)
        cfg.pop("qwen4_mtp_spec",None)
        cfg["qwen4_mtp_mode"]="off"
    elif mtp < 2:
        raise ValueError("Native IQ3 pack needs a verify window of at least 2")
    else:
        cfg["qwen4_mtp_spec"]=mtp
    cfg["env"].update(STRATA_KV_GROW="0", STRATA_RAM_KEEP_GIB="5",
                      STRATA_RESIDENT_HEADROOM_GIB="5", STRATA_RESIDENT_PIN=str(int(pin)), STRATA_SSD_KEEPALIVE="0")
    if hc_q8 is not None:
        cfg["env"]["STRATA_HC_Q8"]=str(int(hc_q8))
    cfg["shape_title"]="Qwen4 35B GSQ-RCO IQ3 portable"
    cfg["codex_compaction_cache"]=False
    cfg["user_defaults"]["codex_compaction_cache"]=False
    extreme=profile("3_ext_strata")
    for key in ("--native","--native-dense-gguf","--pack","--ple-gguf","--kv"):
        if arg(cfg,key) != arg(extreme,key):
            raise ValueError("IQ3 baseline mismatch")
    return enable_vision(cfg,threads=workers) if vision else cfg
