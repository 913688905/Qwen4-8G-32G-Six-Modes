#!/usr/bin/env python3
"""Fast 1M Triage for Stage 5 Finalists (C3 archive, C4 Basalt DFlash2 1M, C2 Strata DFlash2 1M).
Measures exact 1M startup VRAM/RAM/SSD-expert placement + prose speed in ~45s each so any
underperforming 1M finalist is eliminated immediately without wasting 30 minutes."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

sys.path.insert(0, r"<BENCH_DATA_ROOT>\_bench_suite")
import bench_runner as br
import run_stage5_longctx as s5
import strata_harness as sh

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NO_PROXY = {"http": None, "https": None}
RAW_DIR = s5.RAW_DIR


def save_c3_archive() -> None:
    p = RAW_DIR / "C3_Std_Basalt_1M_triage.json"
    obj = {
        "run_id": "C3_Std_Basalt_1M",
        "title": "標準組 Basalt｜NVFP4 + MTP (HB10) | 1M int8",
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "status": "ELIMINATED_AT_1M",
        "reason": "NVFP4 (19.4 GiB) + Basalt 1M int8 KV (11.6 GiB pinned RAM + 1.7 GiB VRAM) exceeds 32GB RAM & 8GB VRAM: 7,842/10,240 experts (12.9 GiB) stuck on SSD, only 36 MiB free VRAM (7,775 MiB used -> WDDM spill). Even 39-token prompt decoded at only 6.82 t/s (vs Strata C1 35.0 t/s at 961,779 tokens).",
        "vram_used_mib": 7775,
        "vram_free_mib": 36,
        "ram_avail_gib": 6.69,
        "experts_on_ssd": 7842,
        "ssd_experts_gib": 12.9,
        "short_probe_prompt_tokens": 39,
        "short_probe_comp_tokens": 142,
        "short_probe_s": 20.82,
        "short_probe_tps": 6.82,
    }
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[TRIAGE] Saved C3 archive -> {p}", flush=True)


def quick_probe_candidate(run_id: str, port: int = 18080, probe_tokens: int = 0) -> dict:
    spec = s5.MATRIX[run_id]
    engine = spec["engine"]
    print(f"\n=== FAST 1M TRIAGE: {run_id} ({spec['title']}) ===", flush=True)

    eng_log = RAW_DIR / f"{run_id}_triage_engine.log"
    srv_log = RAW_DIR / f"{run_id}_triage_server.log"
    for p in (eng_log, srv_log):
        if p.exists():
            p.unlink()

    if engine == "strata":
        cfg_path, env, model_name = s5.build_strata_config(spec, f"{run_id}_triage", port, eng_log)
        cmd = [
            s5.STRATA_PY, "-m", "serve.server",
            "--engine", "strata",
            "--config", str(cfg_path),
            "--host", "127.0.0.1",
            "--port", str(port),
            "--min-free-vram-mib", "3500",
        ]
        cwd = s5.CTRL_0177
        log_target = srv_log
    else:
        cfg_path, env, model_name = s5.build_basalt_config(spec, f"{run_id}_triage", port)
        cmd = [str(s5.BASALT_EXE), "serve", "--config", str(cfg_path), "--python", s5.STRATA_PY]
        cwd = str(s5.BASALT_EXE.parent.parent)
        log_target = eng_log

    res: dict = {"run_id": run_id, "title": spec["title"], "engine": engine, "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
    t0 = time.perf_counter()
    with open(log_target, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=lf, stderr=subprocess.STDOUT)

    try:
        loaded = False
        while time.perf_counter() - t0 < 120:
            if proc.poll() is not None:
                res["error"] = f"exited early rc={proc.returncode}"
                break
            try:
                r = requests.get(f"http://127.0.0.1:{port}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200 and r.json().get("loaded", True) is True:
                    loaded = True
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded:
            res.setdefault("error", "load timeout")
            return res

        res["cold_load_s"] = round(time.perf_counter() - t0, 2)
        g = br.sample_gpu()
        sys_s = br.sample_ram_and_engine()
        txt, _ = br.read_log_slice(eng_log, 0)
        res["startup"] = br.parse_engine_startup_log(txt)
        res["post_load_gpu"] = g
        res["post_load_ram_avail_gib"] = sys_s["ram_avail_gib"]
        res["startup_warnings"] = [l.strip() for l in txt.splitlines() if "warning:" in l.lower() or "expert cache" in l.lower() or "resident RAM:" in l or "KV streaming:" in l][:15]
        print(
            f"  Loaded in {res['cold_load_s']}s | VRAM={g.get('vram_used_mib')}MiB (free={g.get('vram_free_mib')}MiB) | "
            f"RAM_avail={sys_s['ram_avail_gib']}GiB | slots={res['startup'].get('gpu_expert_slots')}",
            flush=True,
        )
        for w in res["startup_warnings"][:6]:
            print(f"    LOG: {w}", flush=True)

        # Send prose writing probe (short or 16K)
        if probe_tokens > 0:
            doc = s5.build_writing_corpus(int(probe_tokens * 1.132), s5.SCENARIO_POOL[0], 777)
            prompt = f"{doc}\n\n請簡述主角化名與出身，並用中文小說筆觸寫一段約 250 字的港灣霧夜場景。"
        else:
            prompt = "請用細膩的中文長篇小說筆觸，直接寫一段約 250 字的港灣霧夜對話場景（主角沈孤舟在舊燈塔遇見同伴林霜華）。"

        r1 = s5.run_chat_monitored(
            f"http://127.0.0.1:{port}",
            model_name,
            [{"role": "user", "content": prompt}],
            max_tokens=450,
            temperature=0.65,
            reasoning_effort="low",
            log_path=eng_log,
            timeout_s=120,
        )
        e1 = r1["engine_stats"]
        res["probe"] = {
            "prompt_tokens": r1["prompt_tokens"],
            "completion_tokens": r1["completion_tokens"],
            "ttft_s": r1["ttft_s"],
            "total_s": r1["total_s"],
            "prefill_tps": e1.get("engine_prefill_tps") or r1["wall_prefill_tps"],
            "decode_tps": e1.get("engine_decode_tps") or r1["wall_decode_tps"],
            "draft_accept_pct": e1.get("draft_accept_pct"),
            "gpu_cache_hit_pct": e1.get("gpu_cache_hit_pct"),
            "file_blob_reads": e1.get("file_blob_reads"),
            "hw": r1["hw"],
            "error": r1["error"],
        }
        print(
            f"  PROBE -> prompt={r1['prompt_tokens']} tok | PF={res['probe']['prefill_tps']} t/s | "
            f"DEC={res['probe']['decode_tps']} t/s ({r1['completion_tokens']} tok in {r1['total_s']}s) | "
            f"Temp={r1['hw']['peak_temp_c']}C/{r1['hw']['peak_power_w']}W | VRAM={r1['hw']['peak_vram_mib']}MiB | err={r1['error']}",
            flush=True,
        )
    finally:
        try:
            requests.post(f"http://127.0.0.1:{port}/unload", json={}, timeout=6, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.0)
        sh.kill_tree(proc.pid)
        time.sleep(2.5)
        print(f"  Post-teardown GPU={br.sample_gpu()}", flush=True)

    out_p = RAW_DIR / f"{run_id}_triage.json"
    out_p.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    return res


if __name__ == "__main__":
    save_c3_archive()
    quick_probe_candidate("C4_Ext_Basalt_1M", probe_tokens=0)
    quick_probe_candidate("C2_Ext_Strata_1M", probe_tokens=16000)
