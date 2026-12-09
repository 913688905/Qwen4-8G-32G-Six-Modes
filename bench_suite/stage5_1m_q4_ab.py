#!/usr/bin/env python3
"""60-second A/B Triage: C1 (1207 MTP) vs C2 (DFlash2) at 1M q4_0 KV (zero SSD expert spills!)."""
from __future__ import annotations

import sys
sys.path.insert(0, r"<BENCH_DATA_ROOT>\_bench_suite")
import run_stage5_longctx as s5
import stage5_1m_triage as tr

s5.MATRIX["C1_Std_Strata_1M_q4"] = {
    "run_id": "C1_Std_Strata_1M_q4",
    "title": "標準組 Strata｜GSQ-RCO-IQ3_XXS + 1207 MTP | 1M q4_0 (零SSD極速版)",
    "engine": "strata",
    "model_kind": "gsq",
    "drafter": "mtp",
    "spec": 4,
    "max_context": 1048576,
    "kv": "q4_0",
    "kv_resident": 20480,
    "vram_resv": 1600,
    "prefill": "1024",
    "res_budget": 11.5,
    "pool_workers": 6,
    "prompt_cache": 2,
    "env_overrides": {
        "STRATA_RESIDENT_PIN": "0",
        "STRATA_RAM_KEEP_GIB": "1",
        "STRATA_RESIDENT_HEADROOM_GIB": "1",
    },
    "depths": [960000],
}

s5.MATRIX["C2_Ext_Strata_1M_q4"] = {
    "run_id": "C2_Ext_Strata_1M_q4",
    "title": "極限組 Strata｜GSQ-RCO-IQ3_XXS + DFlash2(0.50) | 1M q4_0 (零SSD極速版)",
    "engine": "strata",
    "model_kind": "gsq",
    "drafter": "dflash2",
    "spec": 6,
    "draft_conf": 0.50,
    "max_context": 1048576,
    "kv": "q4_0",
    "kv_resident": 20480,
    "vram_resv": 1664,
    "prefill": "1024",
    "res_budget": 11.5,
    "pool_workers": 6,
    "prompt_cache": 2,
    "env_overrides": {
        "STRATA_RESIDENT_PIN": "0",
        "STRATA_RAM_KEEP_GIB": "1",
        "STRATA_RESIDENT_HEADROOM_GIB": "1",
    },
    "depths": [960000],
}

tr.quick_probe_candidate("C1_Std_Strata_1M_q4", probe_tokens=16000)
tr.quick_probe_candidate("C2_Ext_Strata_1M_q4", probe_tokens=16000)
