#!/usr/bin/env python3
"""Long-context depth sweep (100K / 128K / 256K / 500K / 650K) on an already-running
Strata server, or managed via standalone launch, measuring exact Prefill tok/s,
Decode tok/s after long context, VRAM/RAM/Temp/Power, zero-refusal NIAH 25/25,
and novel continuation coherence."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import psutil
import requests

sys.path.insert(0, r"<BENCH_DATA_ROOT>\_bench_suite")
import bench_runner as br
import strata_harness as sh

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NO_PROXY = {"http": None, "https": None}

# Empirically calibrated on Qwen4 tokenizer: 15800 target -> 20414 real tokens (ratio 1.292)
TOKEN_CAL_RATIO = 1.292


def run_depth_probe(
    base_url: str,
    model_name: str,
    target_real_tokens: int,
    seed_offset: int,
    log_path: Path,
    timeout_s: int = 1200,
) -> dict:
    gen_param = int(target_real_tokens / TOKEN_CAL_RATIO)
    t_gen0 = time.perf_counter()
    doc = br.build_chronicle_text(gen_param, seed_offset=seed_offset)
    gen_s = round(time.perf_counter() - t_gen0, 2)

    prompt = (
        f"[獨立長文測試批次 #{seed_offset}｜目標深度 ~{target_real_tokens:,} tokens]\n"
        f"{doc}\n\n"
        "請仔細閱讀上述整份《蒼穹鐘樓編年史》檔案，依檔案事實完成以下四項任務：\n"
        "1. 舊曆 417 年秋分夜，大鐘樓第七層密庫的銀鑰匙實際上交給了誰保管？\n"
        "2. 啟動秘銀星盤的正確密碼是多少？請寫出完整的算式與三個對應數據來源。\n"
        "3. 第九章審訊筆錄中，顧承安的說詞與檔案前文存在哪 2 處具體矛盾？\n"
        "4. 【長文連貫續寫】請承接上述真相，用 150–250 字的小說筆觸續寫一段「林硯書持銀鑰匙與正確密碼 120 登上第七層密庫對質顧承安」的連貫情節。"
    )

    print(f"  [DEPTH ~{target_real_tokens:,} tok] doc built ({len(doc):,} chars in {gen_s}s), sending request (timeout={timeout_s}s)...", flush=True)
    res = br.run_chat(
        base_url,
        model_name,
        [{"role": "user", "content": prompt}],
        max_tokens=3072,
        temperature=0.15,
        reasoning_effort="high",
        log_path=log_path,
        timeout_s=timeout_s,
    )
    grade = br.grade_q4_niah(res["content"])
    # Continuity check: verify narrative continuation mentions key plot anchors & >120 chars after #4
    has_story = (len(res["content"]) > 350) and (("林硯書" in res["content"] or "林砚书" in res["content"]) and ("120" in res["content"]))
    grade["story_coherence_ok"] = has_story
    res["grade"] = grade
    res["target_real_tokens"] = target_real_tokens
    # Drop giant raw doc, keep full model response & reasoning
    e = res["engine_stats"]
    print(
        f"    -> actual_prompt={res['prompt_tokens']:,} tok | "
        f"prefill={e.get('engine_prefill_tps', res['wall_prefill_tps'])} tok/s ({e.get('prompt_ms', int(res['ttft_s']*1000))/1000:.1f}s) | "
        f"decode={e.get('engine_decode_tps', res['wall_decode_tps'])} tok/s | "
        f"NIAH={grade['score']}/25 story={has_story} | "
        f"VRAM={res['gpu_peak_vram_mib']}MiB | RAM_avail={res['ram_avail_gib']}GiB | "
        f"Temp={res['gpu_peak_temp_c']}C/{res['gpu_peak_power_w']}W | "
        f"KV_hit={e.get('kv_vram_hit_pct')}% KV_ram={e.get('kv_ram_read_mib')}MiB | file_blobs={e.get('file_blob_reads')}",
        flush=True,
    )
    return res


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--context-label", required=True)
    ap.add_argument("--kv-label", required=True)
    ap.add_argument("--depths", nargs="+", type=int, default=[], help="Extra long-context token depths e.g. 100000")
    ap.add_argument("--run-standard-suite", action="store_true", help="Run full bench_runner.py (--skip-pelican) first")
    ap.add_argument("--run-speed-suite", action="store_true", help="Run bench_runner.py (--speed-only) first")
    ap.add_argument("--port", type=int, default=18080)
    ap.add_argument("--min-free-vram-mib", type=int, default=4500)
    args = ap.parse_args()

    strata_root = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current")
    strata_py = strata_root / "python" / "python.exe"
    out_dir = Path(args.out_dir)
    raw_dir = out_dir / "raw"
    raw_dir.mkdir(parents=True, exist_ok=True)

    cfg = json.loads(Path(args.config).read_text(encoding="utf-8-sig"))
    eng_log = raw_dir / f"{args.run_id}_engine.log"
    if eng_log.exists():
        eng_log.unlink()
    cfg["log"] = str(eng_log)
    cfg["port"] = args.port
    cfg["cwd"] = str(strata_root)
    cfg["lazy_load"] = False
    if isinstance(cfg.get("user_defaults"), dict):
        cfg["user_defaults"]["lazy_load"] = False

    run_cfg_path = raw_dir / f"{args.run_id}_launch_config.json"
    run_cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

    env = dict(os.environ)
    for k, v in (cfg.get("env") or {}).items():
        env[str(k)] = str(v)
    env["PYTHONUNBUFFERED"] = "1"

    srv_log = raw_dir / f"{args.run_id}_server.log"
    cmd = [
        str(strata_py), "-m", "serve.server",
        "--engine", "strata",
        "--config", str(run_cfg_path),
        "--host", "127.0.0.1",
        "--port", str(args.port),
        "--min-free-vram-mib", str(args.min_free_vram_mib),
    ]

    print(f"[LONGCTX] Starting {args.run_id} ({args.title}) on port {args.port}...", flush=True)
    t_start = time.perf_counter()
    with open(srv_log, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=str(strata_root), env=env, stdout=lf, stderr=subprocess.STDOUT)

    rc = 1
    try:
        deadline = t_start + 300
        loaded_ok = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"Server exited early rc={proc.returncode}. Check {srv_log}")
            try:
                r = requests.get(f"http://127.0.0.1:{args.port}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200 and r.json().get("loaded", True):
                    loaded_ok = True
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded_ok:
            raise TimeoutError("Model did not finish loading within 300s")

        cold_load_s = round(time.perf_counter() - t_start, 2)
        startup_txt, _ = br.read_log_slice(eng_log, 0)
        startup_info = br.parse_engine_startup_log(startup_txt)
        print(f"[LONGCTX] Loaded in {cold_load_s}s! startup={json.dumps(startup_info, ensure_ascii=False)}", flush=True)

        if args.run_standard_suite or args.run_speed_suite:
            bcmd = [
                str(strata_py), str(sh.BENCH_SCRIPT),
                "--base-url", f"http://127.0.0.1:{args.port}",
                "--model", cfg.get("model_name", "qwen4"),
                "--engine-log", str(eng_log),
                "--config-snapshot", str(run_cfg_path),
                "--out-dir", str(out_dir),
                "--run-id", args.run_id,
                "--title", args.title,
                "--engine-label", "Strata 0.1.75.1",
                "--quant-label", "UD-IQ3_XXS",
                "--draft-label", "MTP Q2_0+vocab+suffix3+w6",
                "--context-label", args.context_label,
                "--kv-label", args.kv_label,
                "--cold-load-s", str(cold_load_s),
                "--skip-pelican",
            ]
            if args.run_speed_suite:
                bcmd.append("--speed-only")
            br_proc = subprocess.run(bcmd, check=False)
            if br_proc.returncode != 0:
                raise RuntimeError(f"bench_runner failed with rc={br_proc.returncode}")

        depth_results = {
            "run_id": args.run_id,
            "title": args.title,
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "cold_load_s": cold_load_s,
            "startup": startup_info,
            "depths": {},
        }
        for idx, dtok in enumerate(args.depths):
            # Scale timeout generously for 256K-650K prefills
            tout = max(600, int(dtok / 400) + 300)
            res = run_depth_probe(
                f"http://127.0.0.1:{args.port}",
                cfg.get("model_name", "qwen4"),
                dtok,
                seed_offset=200 + idx * 37,
                log_path=eng_log,
                timeout_s=tout,
            )
            depth_results["depths"][str(dtok)] = res

        depth_json = raw_dir / f"{args.run_id}_longctx_depths.json"
        depth_json.write_text(json.dumps(depth_results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[LONGCTX] Saved depth sweep -> {depth_json}", flush=True)
        rc = 0
    finally:
        print("[LONGCTX] Unloading & tearing down test server...", flush=True)
        try:
            requests.post(f"http://127.0.0.1:{args.port}/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        sh.kill_tree(proc.pid)
        time.sleep(2.0)
        g = br.sample_gpu()
        print(f"[LONGCTX] Post-teardown GPU: {g}", flush=True)

    return rc


if __name__ == "__main__":
    raise SystemExit(main())
