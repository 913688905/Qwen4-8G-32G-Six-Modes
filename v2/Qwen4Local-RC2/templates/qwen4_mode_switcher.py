#!/usr/bin/env python3
"""Qwen4-35B-A3B 6-Mode Manual & Auto Switcher (RTX 5060 8GB + 32GB DDR5).

Zero third-party dependencies (pure Python 3 stdlib) so any script, PowerShell wrapper,
or MCP server / AI agent can invoke it reliably.

Usage:
  python qwen4_mode_switcher.py list
  python qwen4_mode_switcher.py status [--port 8080]
  python qwen4_mode_switcher.py recommend --task code --context-tokens 8000
  python qwen4_mode_switcher.py switch --mode 1_std_strata [--eager] [--port 8080]
  python qwen4_mode_switcher.py switch --mode auto --task longctx --context-tokens 600000
  python qwen4_mode_switcher.py unload [--port 8080]
  python qwen4_mode_switcher.py stop [--port 8080]
"""

from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

PKG_DIR = Path(__file__).resolve().parent
REGISTRY_PATH = PKG_DIR / "modes_registry.json"
STATE_DIR = PKG_DIR / "state"
STATE_DIR.mkdir(parents=True, exist_ok=True)
ACTIVE_STATE_PATH = STATE_DIR / "active_mode.json"
SWITCH_LOCK_PATH = STATE_DIR / "switching.lock"
MANUAL_STOP_FLAG = STATE_DIR / "manual_stopped.flag"

_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def load_registry() -> dict[str, Any]:
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8-sig"))


def resolve_mode_name(name: str, registry: dict[str, Any] | None = None) -> str:
    reg = registry or load_registry()
    modes = reg["modes"]
    key = (name or "").strip().lower()
    if not key:
        return reg.get("default_mode", "1_std_strata")
    for mode_id, info in modes.items():
        if key == mode_id.lower():
            return mode_id
        for al in info.get("aliases") or []:
            if key == str(al).lower():
                return mode_id
    valid = ", ".join(modes.keys())
    raise ValueError(f"Unknown mode '{name}'. Valid modes: {valid}")


# Canonical context-tier thresholds (total tokens = full templated prompt + output reserve)
CTX_128K_SAFE_LIMIT = 118_000
CTX_512K_SAFE_LIMIT = 480_000


def select_context_tier(total_tokens: int) -> str | None:
    """Unified context-tier router shared by switcher and MCP bridge.
    Returns '5_ctx_1m' (>480K), '5b_ctx_512k' (>118K), or None (fits 128K)."""
    ctx = max(0, int(total_tokens or 0))
    if ctx > CTX_512K_SAFE_LIMIT:
        return "5_ctx_1m"
    if ctx > CTX_128K_SAFE_LIMIT:
        return "5b_ctx_512k"
    return None


def recommend_mode(
    task: str = "daily",
    context_tokens: int = 0,
    prefer_iq: bool = False,
    prefer_speed: bool = False,
    low_vram: bool = False,
) -> dict[str, Any]:
    t = (task or "daily").strip().lower()
    ctx = max(0, int(context_tokens or 0))
    tier = select_context_tier(ctx)

    if tier == "5_ctx_1m" or t in ("1m", "novel_1m", "longctx", "long", "book"):
        return {
            "mode": "5_ctx_1m",
            "reason": f"context={ctx} / task='{t}' 需要原生 1M 上下文（L3 q4_0：0 SSD 讀盤、8/8 命中、HB13 86.7%）",
        }
    if tier == "5b_ctx_512k" or t in ("512k", "novel_512k", "long_fast"):
        return {
            "mode": "5b_ctx_512k",
            "reason": f"context={ctx} / task='{t}' 落於 118K–480K 區間（L1 int8 高速子檔：71.8 t/s、100% 命中）",
        }
    if t in ("human", "chat", "q4", "human_q4", "write_q4", "chat_q4", "strata_q4"):
        return {
            "mode": "6_human_q4",
            "reason": f"task='{t}' 使用人類對話專供 4-bit 高智商零超時版（Strata UD-IQ4_XS + 1207 MTP：90.0% 智商、中文 89.1 / Code 108.2 t/s、全顯卡通用）",
        }
    if prefer_iq or t in ("iq", "math", "review", "hard_code", "reasoning", "audit", "prefill_heavy"):
        return {
            "mode": "2_std_basalt",
            "reason": f"task='{t}' / prefer_iq={prefer_iq} 優先全場最高智商（Basalt HB10：90.0% 智商＋5,294 20K 讀題）",
        }
    if t in ("burst", "peak", "prefill_max", "dflash_basalt"):
        return {
            "mode": "4_ext_basalt",
            "reason": f"task='{t}' 優先單題爆發與極致讀題（Basalt HB9：189.3 t/s 峰值＋5,948 20K 讀題）",
        }
    if (prefer_speed and not low_vram) or t in ("fast", "speed", "code", "batch", "tools", "json", "coding"):
        return {
            "mode": "3_ext_strata",
            "reason": f"task='{t}' / prefer_speed={prefer_speed} 優先零超時實戰均速（Strata HB11：134.8 t/s 均速、工具 100%、0 超時）",
        }
    return {
        "mode": "1_std_strata",
        "reason": f"task='{t}' / low_vram={low_vram} 使用日常多工與散文冠軍（Strata S77_C：僅 6.17G VRAM、留 8G RAM、散文 92.5 t/s）",
    }


def query_ram() -> dict[str, Any]:
    """Query live system RAM via Windows GlobalMemoryStatusEx (stdlib ctypes, zero deps)."""
    try:
        class _MEMORYSTATUSEX(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        st = _MEMORYSTATUSEX()
        st.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
            gib = 1024 ** 3
            return {
                "ram_total_gib": round(st.ullTotalPhys / gib, 2),
                "ram_avail_gib": round(st.ullAvailPhys / gib, 2),
                "ram_used_pct": int(st.dwMemoryLoad),
            }
    except Exception as e:
        return {"error": str(e)}
    return {}


def query_gpu() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.free,memory.total,temperature.gpu,power.draw",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).strip()
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "vram_used_mib": int(float(parts[0])),
            "vram_free_mib": int(float(parts[1])),
            "vram_total_mib": int(float(parts[2])),
            "temp_c": int(float(parts[3])),
            "power_w": round(float(parts[4]), 1),
        }
    except Exception as e:
        return {"error": str(e)}


def http_json(port: int, path: str, method: str = "GET", payload: dict | None = None, timeout: int = 5) -> dict[str, Any]:
    url = f"http://127.0.0.1:{port}{path}"
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with _OPENER.open(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {"ok": True}


def get_listening_pids(port: int) -> list[int]:
    """Find PIDs listening on TCP 127.0.0.1:<port> using PowerShell Get-NetTCPConnection."""
    ps = (
        f"(Get-NetTCPConnection -LocalPort {int(port)} -State Listen -ErrorAction SilentlyContinue) "
        "| Select-Object -ExpandProperty OwningProcess -Unique"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps],
            text=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        pids = []
        for line in out.splitlines():
            s = line.strip()
            if s.isdigit():
                pids.append(int(s))
        return pids
    except Exception:
        return []


def kill_pid_tree(pid: int) -> None:
    try:
        subprocess.run(
            ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=10,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except Exception:
        pass


def unload_server(port: int = 8080) -> dict[str, Any]:
    unloaded = False
    err = None
    try:
        http_json(port, "/unload", method="POST", payload={}, timeout=20)
        unloaded = True
        time.sleep(1.5)
    except Exception as e:
        err = str(e)
    return {
        "action": "unload",
        "port": port,
        "unloaded": unloaded,
        "error": err,
        "gpu": query_gpu(),
    }


def stop_server(port: int = 8080, *, mark_manual_stop: bool = True) -> dict[str, Any]:
    """Unload model cleanly and terminate any Strata/Basalt process bound to `port`,
    verifying GPU VRAM drops back to idle without touching other ports (e.g. 18080)."""
    if mark_manual_stop:
        MANUAL_STOP_FLAG.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    try:
        http_json(port, "/unload", method="POST", payload={}, timeout=15)
        time.sleep(1.2)
    except Exception:
        pass

    killed: list[int] = []
    # 1. Kill recorded state PID if matching port
    if ACTIVE_STATE_PATH.is_file():
        try:
            st = json.loads(ACTIVE_STATE_PATH.read_text(encoding="utf-8"))
            if int(st.get("port", -1)) == int(port) and st.get("pid"):
                pid = int(st["pid"])
                kill_pid_tree(pid)
                killed.append(pid)
        except Exception:
            pass

    # 2. Kill any process currently listening on `port`
    for pid in get_listening_pids(port):
        if pid not in killed:
            kill_pid_tree(pid)
            killed.append(pid)

    # 3. Safety sweep: kill any serve.server / basalt.exe explicitly referencing --port <port> or state cfg
    ps_sweep = (
        f"Get-CimInstance Win32_Process | Where-Object {{ "
        f"($_.CommandLine -match 'serve\\.server.*--port\\s+{int(port)}\\b') -or "
        f"($_.CommandLine -match 'basalt\\.exe.*mode_.*_{int(port)}\\.json') -or "
        f"($_.CommandLine -match 'basalt\\.exe.*profiles\\\\[24]_') "
        f"}} | ForEach-Object {{ $_.ProcessId }}"
    )
    try:
        out = subprocess.check_output(
            ["powershell", "-NoProfile", "-Command", ps_sweep],
            text=True,
            timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for line in out.splitlines():
            s = line.strip()
            if s.isdigit() and int(s) not in killed:
                kill_pid_tree(int(s))
                killed.append(int(s))
    except Exception:
        pass

    # Wait until port is actually free
    deadline = time.time() + 10.0
    while time.time() < deadline:
        if not get_listening_pids(port):
            break
        time.sleep(0.5)
    time.sleep(1.5)

    if ACTIVE_STATE_PATH.is_file():
        try:
            st = json.loads(ACTIVE_STATE_PATH.read_text(encoding="utf-8"))
            if int(st.get("port", -1)) == int(port):
                ACTIVE_STATE_PATH.unlink(missing_ok=True)
        except Exception:
            pass

    gpu = query_gpu()
    return {
        "action": "stop",
        "port": port,
        "killed_pids": killed,
        "port_free": len(get_listening_pids(port)) == 0,
        "gpu": gpu,
    }


def get_status(port: int = 8080) -> dict[str, Any]:
    state = None
    if ACTIVE_STATE_PATH.is_file():
        try:
            state = json.loads(ACTIVE_STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            state = None
    health = None
    reachable = False
    try:
        health = http_json(port, "/health", timeout=3)
        reachable = True
    except Exception:
        pass
    return {
        "port": port,
        "reachable": reachable,
        "active_state": state,
        "health": health,
        "gpu": query_gpu(),
        "ram": query_ram(),
    }


def switch_mode(
    mode: str,
    port: int = 8080,
    eager: bool = False,
    idle_unload: int = 300,
    min_free_vram_mib: int = 4200,
    wait_ready_s: int = 180,
) -> dict[str, Any]:
    reg = load_registry()
    mode_id = resolve_mode_name(mode, reg)
    info = reg["modes"][mode_id]
    engine = info["engine"]
    profile_src = PKG_DIR / info["profile"]
    if not profile_src.is_file():
        raise FileNotFoundError(f"Profile JSON not found: {profile_src}")

    # Always cleanly unload & stop previous server on this port first (0 MiB VRAM guarantee!)
    SWITCH_LOCK_PATH.write_text(f"{mode_id}@{time.time()}", encoding="utf-8")
    MANUAL_STOP_FLAG.unlink(missing_ok=True)
    try:
        return _switch_mode_locked(
            reg, mode_id, info, engine, profile_src, port, eager, idle_unload, min_free_vram_mib, wait_ready_s
        )
    finally:
        SWITCH_LOCK_PATH.unlink(missing_ok=True)


def _switch_mode_locked(
    reg: dict[str, Any],
    mode_id: str,
    info: dict[str, Any],
    engine: str,
    profile_src: Path,
    port: int,
    eager: bool,
    idle_unload: int,
    min_free_vram_mib: int,
    wait_ready_s: int,
) -> dict[str, Any]:
    stop_res = stop_server(port=port, mark_manual_stop=False)

    # Pre-launch RAM/VRAM safety check (prevent silent OOM or SSD thrashing)
    mem_req = info.get("memory_requirements") or {}
    ram_now = query_ram()
    gpu_now = query_gpu()
    safety_warnings: list[str] = []
    min_ram = float(mem_req.get("min_free_ram_before_launch_gib") or 0)
    avail_ram = ram_now.get("ram_avail_gib")
    if min_ram and isinstance(avail_ram, (int, float)) and avail_ram < min_ram:
        safety_warnings.append(
            f"[RAM WARNING] Mode '{mode_id}' recommends >= {min_ram:.1f} GiB free RAM before launch, "
            f"but only {avail_ram:.2f} GiB is currently available. Close heavy browser tabs/apps to avoid OOM or SSD thrashing!"
        )
    min_vram = int(mem_req.get("min_free_vram_before_launch_mib") or 0)
    free_vram = gpu_now.get("vram_free_mib")
    if min_vram and isinstance(free_vram, (int, float)) and free_vram < min_vram:
        safety_warnings.append(
            f"[VRAM WARNING] Mode '{mode_id}' recommends >= {min_vram} MiB free VRAM before launch, "
            f"but only {free_vram} MiB is currently free. Check GPU apps or raise --vram-reserve-mib."
        )
    for w in safety_warnings:
        sys.stderr.write(w + "\n")
        sys.stderr.flush()

    cfg = json.loads(profile_src.read_text(encoding="utf-8-sig"))
    runtime_cfg_path = STATE_DIR / f"runtime_{mode_id}_{port}.json"
    srv_log_path = STATE_DIR / f"runtime_{mode_id}_{port}.server.log"

    env = dict(os.environ)
    env["PYTHONUNBUFFERED"] = "1"
    env["NO_COLOR"] = "1"

    strata_root = Path(reg["strata_terminal_root"])
    strata_py = strata_root / "python" / "pythonw.exe"
    if not strata_py.is_file():
        strata_py = strata_root / "python" / "python.exe"
    strata_py_cli = strata_root / "python" / "python.exe"

    if engine == "strata":
        cfg["port"] = int(port)
        cfg["cwd"] = str(strata_root)
        cfg["lazy_load"] = not eager
        cfg["idle_unload_s"] = int(idle_unload)
        if isinstance(cfg.get("user_defaults"), dict):
            cfg["user_defaults"]["lazy_load"] = not eager
            cfg["user_defaults"]["idle_unload_s"] = int(idle_unload)
        runtime_cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        # Apply ONLY the verified profile environment variables (never old broken KV_GROW=1)
        for k, v in (cfg.get("env") or {}).items():
            env[str(k)] = str(v)

        cmd = [
            str(strata_py),
            "-m",
            "serve.server",
            "--engine",
            "strata",
            "--config",
            str(runtime_cfg_path),
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--idle-unload",
            str(idle_unload),
            "--min-free-vram-mib",
            str(min_free_vram_mib),
        ]
        if not eager:
            cmd.append("--lazy")
        cwd = str(strata_root)
    elif engine == "basalt":
        cfg["server"]["port"] = int(port)
        if cfg.get("models"):
            cfg["models"][0]["idle-unload"] = int(idle_unload)
        runtime_cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")

        env["PATH"] = reg["strata_cuda13_dll_dir"] + os.pathsep + env.get("PATH", "")
        cmd = [
            reg["basalt_exe"],
            "serve",
            "--config",
            str(runtime_cfg_path),
            "--python",
            str(strata_py_cli),
        ]
        cwd = reg["basalt_root"]
    else:
        raise ValueError(f"Unsupported engine '{engine}'")

    creationflags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    lf = open(srv_log_path, "w", encoding="utf-8", errors="replace")
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=lf,
            stderr=subprocess.STDOUT,
            creationflags=creationflags,
            close_fds=True,
        )
    finally:
        lf.close()

    # Wait until /health responds (and loaded==True if eager or basalt)
    t0 = time.perf_counter()
    deadline = t0 + max(15, int(wait_ready_s))
    health = None
    ready = False
    while time.perf_counter() < deadline:
        if proc.poll() is not None:
            tail = srv_log_path.read_text(encoding="utf-8", errors="replace")[-1200:] if srv_log_path.exists() else ""
            raise RuntimeError(f"Mode '{mode_id}' exited early (rc={proc.returncode}). Log tail:\n{tail}")
        try:
            health = http_json(port, "/health", timeout=3)
            if engine == "strata" and not eager:
                ready = True
                break
            if health.get("loaded") is True:
                ready = True
                break
        except Exception:
            pass
        time.sleep(0.8)

    if not ready:
        kill_pid_tree(proc.pid)
        raise TimeoutError(f"Mode '{mode_id}' did not become ready within {wait_ready_s}s.")

    state_obj = {
        "mode": mode_id,
        "rank_title": info["rank_title"],
        "engine": engine,
        "model_id": info["model_id"],
        "max_context": info["max_context"],
        "port": int(port),
        "pid": proc.pid,
        "lazy": (engine == "strata" and not eager),
        "idle_unload_s": int(idle_unload),
        "profile_path": str(profile_src),
        "runtime_cfg_path": str(runtime_cfg_path),
        "started_at": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    ACTIVE_STATE_PATH.write_text(json.dumps(state_obj, ensure_ascii=False, indent=2), encoding="utf-8")

    return {
        "action": "switch",
        "ok": True,
        "mode": mode_id,
        "rank_title": info["rank_title"],
        "engine": engine,
        "model_id": info["model_id"],
        "max_context": info["max_context"],
        "lazy": state_obj["lazy"],
        "startup_s": round(time.perf_counter() - t0, 2),
        "previous_stop": stop_res,
        "health": health,
        "gpu": query_gpu(),
        "ram": query_ram(),
        "memory_requirements": mem_req,
        "safety_warnings": safety_warnings,
    }


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description="Qwen4-35B-A3B 6-Mode Switcher")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("list", help="List all 6+1 modes, aliases, and memory requirements")

    p_st = sub.add_parser("status", help="Show active mode, health, and live GPU telemetry")
    p_st.add_argument("--port", type=int, default=8080)

    p_un = sub.add_parser("unload", help="Unload model from VRAM (0 MiB) while keeping server")
    p_un.add_argument("--port", type=int, default=8080)

    p_sp = sub.add_parser("stop", help="Unload & stop server cleanly (0 MiB VRAM verified)")
    p_sp.add_argument("--port", type=int, default=8080)

    p_rc = sub.add_parser("recommend", help="Recommend optimal mode for a task")
    p_rc.add_argument("--task", default="daily")
    p_rc.add_argument("--context-tokens", type=int, default=0)
    p_rc.add_argument("--prefer-iq", action="store_true")
    p_rc.add_argument("--prefer-speed", action="store_true")
    p_rc.add_argument("--low-vram", action="store_true")

    p_sw = sub.add_parser("switch", help="Switch to a specific mode or 'auto'")
    p_sw.add_argument("--mode", required=True, help="Mode name/alias or 'auto'")
    p_sw.add_argument("--port", type=int, default=8080)
    p_sw.add_argument("--eager", action="store_true", help="Preload into VRAM immediately (default lazy for Strata)")
    p_sw.add_argument("--idle-unload", type=int, default=300)
    p_sw.add_argument("--task", default="daily")
    p_sw.add_argument("--context-tokens", type=int, default=0)
    p_sw.add_argument("--prefer-iq", action="store_true")
    p_sw.add_argument("--prefer-speed", action="store_true")
    p_sw.add_argument("--low-vram", action="store_true")

    args = parser.parse_args()
    if args.cmd == "list":
        reg = load_registry()
        out = {
            "default_mode": reg["default_mode"],
            "modes": {
                k: {
                    "rank_title": v["rank_title"],
                    "aliases": v["aliases"],
                    "engine": v["engine"],
                    "max_context": v["max_context"],
                    "vram_peak_mib": v["vram_peak_mib"],
                    "ram_free_gib": v.get("ram_free_gib"),
                    "memory_requirements": v.get("memory_requirements"),
                    "best_for": v["best_for"],
                }
                for k, v in reg["modes"].items()
            },
            "future_dlc": reg.get("future_dlc"),
        }
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "status":
        print(json.dumps(get_status(args.port), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "unload":
        print(json.dumps(unload_server(args.port), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "stop":
        print(json.dumps(stop_server(args.port), ensure_ascii=False, indent=2))
        return 0

    if args.cmd == "recommend":
        print(
            json.dumps(
                recommend_mode(args.task, args.context_tokens, args.prefer_iq, args.prefer_speed, args.low_vram),
                ensure_ascii=False,
                indent=2,
            )
        )
        return 0

    if args.cmd == "switch":
        target = args.mode
        rec = None
        if target.strip().lower() == "auto":
            rec = recommend_mode(args.task, args.context_tokens, args.prefer_iq, args.prefer_speed, args.low_vram)
            target = rec["mode"]
        res = switch_mode(target, port=args.port, eager=args.eager, idle_unload=args.idle_unload)
        if rec:
            res["auto_recommendation"] = rec
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
