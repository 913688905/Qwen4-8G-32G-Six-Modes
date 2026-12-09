#!/usr/bin/env python3
"""Step 3: 4-Way Authoritative 30-Item High-Difficulty Showdown.

Runs the exact same 30 hard items (greedy temp=0.0, effort=low, max_tokens=8192) on:
  1. Strata 0.1.75.1 + UD-IQ4_XS (E2B: PIN=0 16.2G + Q2_0 MTP CJK vocab)
  2. Strata 0.1.75.1 + UD-IQ3_XXS (E2E: Pinned 12G + Q2_0 MTP CJK vocab)
  3. Basalt 0.7.1 + NVFP4 Lossless (S4J: Elastic KV + MTP + w10)
  4. Basalt 0.7.1 + NVFP4 Turbo (S4H: Elastic KV + MTP + w6 + relaxed-drafting 0.15 + route-prior 1.0)
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil
import requests

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
NO_PROXY = {"http": None, "https": None}

STRATA_ROOT = Path(r"<USER_PROFILE>\AppData\Local\Strata\terminal\current")
STRATA_PY = STRATA_ROOT / "python" / "python.exe"
BASALT_ROOT = Path(r"<BASALT_ROOT>")
BASALT_EXE = BASALT_ROOT / "bin" / "basalt.exe"
CUDA13_DLL_DIR = r"<USER_PROFILE>\AppData\Local\Strata\components\shapes\q4_lite\engine\0.1.75.1-windows-x86_64-cuda-cuda13"
HARD_BENCH = Path(r"<BENCH_DATA_ROOT>\_bench_suite\hard_bench_30.py")

OUT_DIR = Path(r"<BENCH_DATA_ROOT>\05b_Strata破牆優化與權威30題橫評")
RAW_DIR = OUT_DIR / "raw"
RAW_DIR.mkdir(parents=True, exist_ok=True)


def kill_tree(pid: int) -> None:
    try:
        parent = psutil.Process(pid)
    except psutil.NoSuchProcess:
        return
    children = parent.children(recursive=True)
    for c in children:
        try:
            c.terminate()
        except Exception:
            pass
    try:
        parent.terminate()
    except Exception:
        pass
    _, alive = psutil.wait_procs(children + [parent], timeout=6)
    for p in alive:
        try:
            p.kill()
        except Exception:
            pass


def run_candidate(
    run_id: str,
    label: str,
    engine_kind: str,  # "strata" | "basalt"
    cfg_src: Path,
    port: int = 18080,
) -> dict:
    print(f"\n============================================================", flush=True)
    print(f"STARTING {run_id}: {label} ({engine_kind})", flush=True)
    print(f"============================================================", flush=True)

    cfg = json.loads(cfg_src.read_text(encoding="utf-8-sig"))
    srv_log = RAW_DIR / f"{run_id}_server.log"
    eng_log = RAW_DIR / f"{run_id}_engine.log"
    for lp in (srv_log, eng_log):
        if lp.exists():
            lp.unlink()

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"

    if engine_kind == "strata":
        cfg["log"] = str(eng_log)
        cfg["port"] = port
        cfg["cwd"] = str(STRATA_ROOT)
        cfg["lazy_load"] = False
        if isinstance(cfg.get("user_defaults"), dict):
            cfg["user_defaults"]["lazy_load"] = False
        run_cfg = RAW_DIR / f"{run_id}_cfg.json"
        run_cfg.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        for k, v in (cfg.get("env") or {}).items():
            env[str(k)] = str(v)
        cmd = [
            str(STRATA_PY), "-m", "serve.server",
            "--engine", "strata",
            "--config", str(run_cfg),
            "--host", "127.0.0.1",
            "--port", str(port),
            "--min-free-vram-mib", "4500",
        ]
        cwd = str(STRATA_ROOT)
        model_id = cfg.get("model_name", "qwen4")
        log_target = srv_log
    else:
        cfg.setdefault("server", {})
        cfg["server"]["host"] = "127.0.0.1"
        cfg["server"]["port"] = port
        cfg["server"]["request-lines"] = True
        run_cfg = RAW_DIR / f"{run_id}_cfg.json"
        run_cfg.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        env["PATH"] = CUDA13_DLL_DIR + os.pathsep + env.get("PATH", "")
        cmd = [str(BASALT_EXE), "serve", "--config", str(run_cfg), "--python", str(STRATA_PY)]
        cwd = str(BASALT_ROOT)
        model_id = (cfg.get("models") or [{}])[0].get("alias", "qwen4-35b-nvfp4")
        log_target = eng_log

    t0 = time.perf_counter()
    with open(log_target, "w", encoding="utf-8", errors="replace") as lf:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdout=lf, stderr=subprocess.STDOUT)

    out_json = RAW_DIR / f"{run_id}_hard30.json"
    summary = {"run_id": run_id, "label": label, "engine": engine_kind, "rc": 1}

    try:
        deadline = t0 + 240
        loaded = False
        while time.perf_counter() < deadline:
            if proc.poll() is not None:
                raise RuntimeError(f"{run_id} server exited early with code {proc.returncode}")
            try:
                r = requests.get(f"http://127.0.0.1:{port}/health", timeout=3, proxies=NO_PROXY)
                if r.status_code == 200 and r.json().get("loaded", True) is True:
                    loaded = True
                    break
            except Exception:
                pass
            time.sleep(1.0)
        if not loaded:
            raise TimeoutError(f"{run_id} did not load within 240s")

        # Confirm model_id from /v1/models if available
        try:
            mr = requests.get(f"http://127.0.0.1:{port}/v1/models", timeout=5, proxies=NO_PROXY)
            if mr.status_code == 200 and (mr.json().get("data") or []):
                model_id = mr.json()["data"][0].get("id") or model_id
        except Exception:
            pass

        cold_s = round(time.perf_counter() - t0, 2)
        print(f"[{run_id}] Loaded in {cold_s}s (model={model_id}). Running 30 hard items...", flush=True)

        bcmd = [
            str(STRATA_PY), str(HARD_BENCH),
            "--base-url", f"http://127.0.0.1:{port}",
            "--model", model_id,
            "--run-id", run_id,
            "--label", label,
            "--out-json", str(out_json),
        ]
        rc = subprocess.run(bcmd, check=False).returncode
        summary["rc"] = rc
        summary["cold_load_s"] = cold_s
        if out_json.exists():
            data = json.loads(out_json.read_text(encoding="utf-8"))
            summary.update({
                "total_pass": data["total_pass"],
                "total_items": data["total_items"],
                "accuracy_pct": data["accuracy_pct"],
                "pillars": data["pillars"],
                "wall_total_s": data["wall_total_s"],
                "avg_wall_tps": data["avg_wall_tps"],
                "peak_vram_mib": data["peak_vram_mib"],
                "peak_temp_c": data["peak_temp_c"],
                "peak_power_w": data["peak_power_w"],
                "error_count": data["error_count"],
            })
    finally:
        print(f"[{run_id}] Unloading and tearing down server...", flush=True)
        try:
            requests.post(f"http://127.0.0.1:{port}/unload", json={}, timeout=10, proxies=NO_PROXY)
        except Exception:
            pass
        time.sleep(1.5)
        kill_tree(proc.pid)
        time.sleep(2.5)
        try:
            gpu = subprocess.check_output(
                ["nvidia-smi", "--query-gpu=memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader"],
                text=True, timeout=5,
            ).strip()
            print(f"[{run_id}] Post-teardown GPU: {gpu}", flush=True)
        except Exception:
            pass

    return summary


def main() -> int:
    candidates = [
        (
            "HB1_Strata_IQ4_E2B",
            "Strata 0.1.75.1 | UD-IQ4_XS (PIN=0 16.2G + CJK MTP)",
            "strata",
            Path(r"<BENCH_DATA_ROOT>\05b_Strata破牆優化與權威30題橫評\raw\E2B_IQ4_MTP_VOCAB_FULL_launch_config.json"),
        ),
        (
            "HB2_Strata_IQ3_E2E",
            "Strata 0.1.75.1 | UD-IQ3_XXS (Pinned 12G + CJK MTP)",
            "strata",
            Path(r"<BENCH_DATA_ROOT>\05b_Strata破牆優化與權威30題橫評\raw\E2E_IQ3_MTP_VOCAB_FULL_launch_config.json"),
        ),
        (
            "HB3_Basalt_S4J_Lossless",
            "Basalt 0.7.1 | NVFP4 Lossless (S4J: MTP w10)",
            "basalt",
            Path(r"<BENCH_DATA_ROOT>\05_Phase5_Basalt071_NVFP4\raw\S4J_Basalt_128K_w10_mtp_opt_basalt_config.json"),
        ),
        (
            "HB4_Basalt_S4H_Turbo",
            "Basalt 0.7.1 | NVFP4 Turbo (S4H: MTP w6 + relaxed 0.15)",
            "basalt",
            Path(r"<BENCH_DATA_ROOT>\05_Phase5_Basalt071_NVFP4\raw\S4H_Basalt_128K_mode3_turbo_basalt_config.json"),
        ),
    ]

    all_sums = []
    for run_id, label, kind, cfg_p in candidates:
        all_sums.append(run_candidate(run_id, label, kind, cfg_p))

    out = RAW_DIR / "hard_bench_4way_summary.json"
    out.write_text(json.dumps(all_sums, ensure_ascii=False, indent=2), encoding="utf-8")
    print("\n================ 4-WAY HARD BENCH 30 FINAL SUMMARY ================", flush=True)
    for s in all_sums:
        print(
            f"{s['run_id']:25s} | {s.get('total_pass','?')}/30 ({s.get('accuracy_pct','?')}%) "
            f"| avg_tps={s.get('avg_wall_tps')} | wall={s.get('wall_total_s')}s "
            f"| {s.get('peak_temp_c')}C/{s.get('peak_power_w')}W | err={s.get('error_count')} | {s.get('pillars')}",
            flush=True,
        )
    print(f"Saved: {out}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
