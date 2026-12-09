---
name: qwen4-local
description: >-
  Collaborate with the local Qwen4-35B-A3B 6-Mode Switcher (Strata 0.1.77 + Basalt 0.7.1)
  on 127.0.0.1:8080 via the qwen4-local MCP server. Supports daily/prose, 90% IQ Basalt, 134.8 t/s
  zero-timeout Strata DFlash2, 189 t/s burst, native 1M long-context, and 4-bit all-GPU human Q4 mode at zero cloud cost.
---

# Local Qwen4-35B-A3B 6-Mode Collaboration Playbook (`qwen4-local` MCP v2.1)

Local Qwen4-35B-A3B runs on `http://127.0.0.1:8080/v1` backed by the 6-Mode Switcher
(`<SWITCHER_DIR>\qwen4_mode_switcher.py`). Every mode switch cleanly
unloads and terminates the previous engine (`0 MiB` VRAM residual) before starting the target mode.

## Available 6 Modes (+ 512K Sub-Preset)
| Mode ID | Aliases | Engine & Formula | Ctx / KV | Speed / IQ Highlights | Min Free RAM / Peak VRAM | Best For |
|---|---|---|---|---|---|---|
| **`1_std_strata`** *(default)* | `daily`, `prose` | Strata `0.1.77` `GSQ-RCO-IQ3` + `1207 Q2 MTP` | `128K int8` | Prose **`92.5 t/s`** (#1), Code `107.7`, `0` timeouts | `≥15G RAM` / `6.17G` | Default daily multitasking, Agent sub-calls, Chinese prose (`0 MiB` idle) |
| **`2_std_basalt`** | `iq`, `smart` | Basalt `0.7.1` `NVFP4` + `MTP 106K` *(50-series ONLY)* | `128K int8` | **30-item `90.0%` (#1 IQ)**, 20K PF **`5,294 t/s`** | `≥20G RAM` / `6.81G` | Hard math/algorithms, strict code review, fast 20K–100K prefill |
| **`3_ext_strata`** | `fast`, `speed` | Strata `0.1.77` `GSQ-RCO-IQ3` + `DFlash2 (c0.50)` | `128K int8` | **30-item avg `134.8 t/s` (#1)**, Tools `100%`, `0` TO | `≥16G RAM` / `6.50G` | Bulk code/test generation, JSON/tool batch work, zero-timeout max throughput |
| **`4_ext_basalt`** | `burst`, `peak` | Basalt `0.7.1` `NVFP4` + `DFlash2` *(50-series ONLY)* | `128K int8` | Peak **`189.3 t/s`**, 20K PF **`5,948 t/s`** (#1) | `≥21G RAM` / `6.90G` | Max burst & prefill (note `v0.7.1` rare 1/30 long-think race until `v0.7.2`) |
| **`5_ctx_1m`** | `1m`, `longctx` | Strata `0.1.77` `GSQ-RCO-IQ3` + `1207 Q2 MTP` | **`1M q4_0`** | `961K` `8/8` hit, `0%` halluc, `0` SSD reads, `86.7%` IQ | `≥21G RAM` / `6.71G` | 500K–1M novels, giant logs/docs (`56–62°C` ultra-cool) |
| **`5b_ctx_512k`** | `512k`, `long_fast` | Strata `0.1.77` `GSQ-RCO-IQ3` + `1207 Q2 MTP` | **`512K int8`** | `496K` `8/8` hit, `71.8 t/s` (2× faster than 1M) | `≥19G RAM` / `6.80G` | 128K–500K fast long-document writing & analysis |
| **`6_human_q4`** | `q4`, `human`, `chat` | Strata `0.1.77` `UD-IQ4_XS` + `1207 Q2 MTP` *(All GPUs)* | `128K int8` | **`90.0%` IQ**, Code **`108.2`**, Prose **`89.1 t/s`**, `0` TO | `≥20G RAM` / `6.64G` | Human-facing high-IQ chat/writing/coding; best 4-bit for 30/40-series & zero-timeout |

## When & How to Call `qwen4-local`
1. **Large Local File / Log Digestion (`qwen4_analyze_files`)**:
   - Pass absolute file paths directly; files >120K tokens automatically upgrade to `5b_ctx_512k` or `5_ctx_1m`!
2. **Mode Switching & Resource Hygiene (`qwen4_control`)**:
   - `qwen4_control(action="list_modes")` or `qwen4_control(action="status")` (includes live `nvidia-smi` VRAM/Temp/Power).
   - `qwen4_control(action="switch_mode", mode="2_std_basalt")` (or `"auto"` with `task` + `context_tokens`).
   - Call `qwen4_control(action="unload")` or `qwen4_control(action="stop")` immediately when finished if the user will launch games, Blender, or ComfyUI (`0 MiB` VRAM verified).
3. **Parameter Rules**:
   - Default `reasoning_effort="off"` for summaries, formatting, translation, creative prose, and direct code generation.
   - Use `reasoning_effort="low"` or `"high"` with `mode="2_std_basalt"` for hard math/logic review (`"medium"` is unsupported by Qwen4 and auto-maps to `"low"`).
   - For pure Chinese creative writing in `5_ctx_1m`, add `"全程純中文輸出，嚴禁夾雜任何英文單詞"` to `system`.
   - Do **not** delegate complex multi-file refactoring, tool orchestration, or image inspection to local Qwen4 unless explicitly asked.
