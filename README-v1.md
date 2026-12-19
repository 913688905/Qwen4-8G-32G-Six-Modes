# 🚀 Qwen4 双引擎极速配置包

> **旧版 v1 指南** · [更新前的完整仓库](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/tree/v1.0.1) · [返回新版入口](README.md)
> 下文沿用上期视频的模式编号，⑥为人类模式。新版⑥为小千。

[![GitHub stars](https://img.shields.io/github/stars/913688905/Qwen4-8G-32G-Six-Modes?style=social)](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/stargazers)
[![License: MIT](https://img.shields.io/badge/License-MIT-3DA639.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2011-0078D6?logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![Hardware](https://img.shields.io/badge/GPU-RTX%205060%208GB%20%2B%2032GB%20DDR5-76B900?logo=nvidia&logoColor=white)](https://github.com/913688905/Qwen4-8G-32G-Six-Modes)
[![Bilibili](https://img.shields.io/badge/Bilibili-185%20t%2Fs%20%E5%AF%A6%E6%B8%AC-00A1D6?logo=bilibili&logoColor=white)](https://www.bilibili.com/video/BV1LyCazyEJx/)

**8GB RTX 5060 Laptop + 32GB DDR5 笔电实测：128K 峰值 189.3 t/s ｜ 原生 1M 零读盘 ｜ 6 大场景一键切换**

![Final 5 Champions Grand Dashboard](results/charts/final_5_champions_grand_dashboard.png)

![Compare 6 Cards Final 5 Champions Strip](results/pelican/compare_6_cards_final_5champions_strip.png)

> **测试平台**：NVIDIA RTX 5060 Laptop GPU（8,151 MiB, Blackwell sm_120）· Intel Core i7-13700HX · 31.72 GiB DDR5-4800 · YMTC 1TB NVMe · Windows 11 · Driver 581.42 / CUDA 13.0
> **测试日期**：2026-12-06 ~ 2026-12-09

---

## 🌍 English Summary

**Running Qwen4-35B-A3B on an 8 GB laptop GPU — 189 t/s at 128K context, 1M context with zero disk reads.**

This repo ships six tested deployment profiles for serving **Qwen4-35B-A3B** (MoE, 35B total / ~3B active) on an **RTX 5060 Laptop 8 GB + 32 GB DDR5** machine, across two independent engines: **Strata** (any RTX 20–50) and **Basalt** (NVFP4, Blackwell `sm_120+` only).

| Metric | Baseline | Best measured |
|:--|:--|:--|
| Decode, short chat | 69.9 t/s @ 64K | **189.3 t/s** peak @ 128K |
| Prefill, 20K prompt | 1,773 t/s | **5,948 t/s** |
| Native context | 64K | **1M tokens, 0 disk reads** |
| 30-task hard benchmark | — | **27/30 (93.1%)** |

Everything is reproducible: `REPRODUCE.md` covers model acquisition, exact CLI flags, and the benchmark harness. Profiles live in `mode_switcher/profiles/`, raw measurements in `results/`.

> All numbers come from one specific machine (RTX 5060 Laptop 8 GB, i7-13700HX, 32 GB DDR5-4800, Windows 11, driver 581.42 / CUDA 13.0). Treat them as a **reproduction target**, not a guarantee — the README's first section explains why your numbers may differ.

---

## ⚠️ 重要事先声明（请务必先读）

> ### 📌 关于数据可重现性
> 不同机型、显卡驱动版本、Windows 背景负载、散热墙触发时机、内存频率皆可能导致表现差异。**请勿预期 100% 数值一致**——本仓库所有数字为特定平台实测结果，仅供参考与复刻比对。

> ### 📌 关于极限峰值数字
> **极限模式（`3_ext_strata` / `4_ext_basalt`）的高光数字（如 `189.3 t/s`、`169.7 t/s`）来源于 30 题硬核实测中的单题峰值／爆发段落，并非所有场景的保底常态。** 请依实际任务需求与可用内存合理选择模式，切勿盲目追求极限峰值！日常多任务建议使用 `1_std_strata`，人类对话建议使用 `6_human_q4`。

> ### 📌 Basalt（NVFP4）显卡限制
> **Basalt（`2_std_basalt`、`4_ext_basalt`）仅限 NVIDIA RTX 50 系列（Blackwell `sm_120+`）。**
> RTX 30 / 40 系列用户请选用全显卡通用的 Strata 模式：`1_std_strata`、`3_ext_strata`、`5_ctx_1m`、`6_human_q4`。

---

## 📊 核心数据跃迁对照表（基线 → 最佳实测）

| 指针 | 阶段 0.5 基线 | 最佳实测 | 提升倍率 |
|:--|:--|:--|:--|
| 短中程解码均速 | 69.9 t/s（64K） | **134.8 t/s**（HB11 30 题总均速, 128K, 0 超时） | **1.93×** |
| 单题持续爆发峰值 | 78.8 t/s | **189.3 t/s**（HB9 M07）；M03 连跑 6,442 tok / 35.1s 均速 185.9 t/s | **2.40×** |
| 中文散文解码 | 62.7 t/s | **92.5 t/s**（S77_C, 128K） | 1.48× |
| 20K 长文读题（Prefill） | 1,773 t/s（16K） | **5,948 t/s**（HB9）/ 5,294 t/s（HB10） | ~3.0× |
| 30 题硬核智商 | — | **最高 27/30（90.0%）**；严格无歧义 29 题 93.1%（Basalt NVFP4） | — |
| 原生上下文极限 | 64K | **原生 1M**（1,048,576 tok / 实吃 961,929 tok / 108.7 万中文本 / 8/8 命中 / 0/3 幻觉） | **16×** |

---

## ⚖️ 为什么不上更高位宽：8 GB 的天花板与我们的取舍

先说实话：**这不是「最优解」，是「8 GB 显存下能拿到的解」。**

RTX 5060 Laptop 只有 8,151 MiB，扣掉 Windows 桌面（约 1.3–1.8 GiB）与引擎开销，真正能给模型的只有 **6.0–6.8 GiB**。Qwen4-35B-A3B 有 10,240 个专家、每 token 激活 8 个 —— 权重核心加 KV 之后，剩下的显存全用来当「专家缓存」。**位宽每上一档，能驻留显存的专家就少一批，命中内存的比例就高一截，速度就掉一段。**

| 权重档位 | 体积 | 卡上可驻留 | 相对速度（量级估算） | 代价 |
|:--|:--|:--|:--|:--|
| `GSQ-RCO-IQ3_XXS` | 15.54 GB | 大量 | **100%** | 中文闲聊略平 |
| `UD-IQ3_XXS` | 17.21 GB | 中量 | ~82% | 体积更大，收益有限 |
| `UD-IQ4_XS`（`6_human_q4`） | 20.15 GB | 少量 | ~60% | 智商更稳，速度明显掉 |
| `UD-Q4_K_XL` | 24.72 GB | 极少 | ~45% | 32 GB 内存压力极大 |
| `Q8_0` | 36.67 GB | 无 | 全走内存，个位数 t/s | 8 GB 卡上不成立 |

> 表中「相对速度」是按专家缓存容量推算的**量级**，不是逐档实测值；只有 `GSQ-RCO-IQ3_XXS` 与 `UD-IQ4_XS` 两档我们是真跑过的（见 `results/json`）。

**因此取舍是这样的：** 不是不知道 4-bit 更聪明，而是 **4-bit 在 8 GB 上要拿约 40% 的速度去换**。与其做一个「什么都凑合」的配置，不如把「不同场景该用哪一档」拆成 6 套 profile —— 要极速、要零超时、要 1M 长文、要人类语气，各自有专属档位。

> 一句话：**我们摸到的是 8 GB 显存的天花板，不是量化的天花板。**

---

## 🚀 如果你有更好的机器 —— 请直接超越我们

这套配置的每一处取舍都是被 8 GB 逼出来的：显存配额、专家缓存、KV 档位、spec 草稿数。**你的卡每多 8 GB，上面的结论就该重算一遍。**

欢迎把这个仓库当**范例**，在你的硬件上做出更强的版本，然后把数据砸回来：

- **16 GB**（5060 Ti / 4070 Ti SUPER）：`--resident-budget-gib` 可抬到 20+，专家命中率冲 95%，无需极端压缩 → 直接上 `UD-IQ4_XS`，甚至 `Q4_K_XL`
- **24 GB**（3090 / 4090 / 5090）：`UD-Q4_K_XL` 基本全驻留，目标 150 t/s+，128K 上下文不再是极限
- **48 GB 以上**（RTX 6000 Ada / 双卡）：`Q8_0` 或 BF16，直接逼近官方精度
- **内存 64 GB +**：把 PLE 表换成 `Q8_0`（`21.76 GB`），同词率可从 89.3% 抬到接近满分

**提交方式**：开 Issue 或 PR，附 `results/json` 里的原始数据 + 一份 profile 文件（`mode_switcher/profiles/*.json`），注明 GPU / 显存 / 内存容量与频率 / 驱动 / 引擎版本 / 完整启动参数。优质的配置我会并进主分支的 profile 列表，并**在 Release 说明里 @ 你署名**。

- GitHub：**@913688905**
- B 站：**@香霖茗**

> 别怕参数难看 —— 这台机器上所有能跑 150 t/s 的参数，一开始都很难看。

---

## 🎛️ 6 大模式（＋512K 彩蛋子档）总览与内存安全表

> ⚡ **防爆内存提醒**：启动前请确认空闲 RAM / VRAM 符合下表要求，否则极易爆内存（OOM）或触发 SSD 换页狂读！

| # | 模式代号 | 定位 | 显卡兼容性 | 启动前建议空闲 RAM | 启动前建议空闲 VRAM | 满载 VRAM | 满载剩余 RAM（32G 机） | 风险提醒 |
|:--|:--|:--|:--|:--|:--|:--|:--|:--|
| 1 | `1_std_strata` | 🟢 **缺省・日常多任务＆散文王** | ✅ RTX 30/40/50 通用 | ≥ 15 GiB | ≥ 6.6 GiB | 6,173 MiB | 7.7–8.0 GiB | 最宽松安全，适合开多网页＋AI Agent 背景 |
| 2 | `2_std_basalt` | 🧠 **90% 全场最高智商＆读题王** | ⚠️ **仅 RTX 50 Blackwell sm_120+** | ≥ 20 GiB | ≥ 7.2 GiB | 6,807 MiB | 3.5–3.9 GiB | 启动前请关重网页/游戏；v0.7.1 极长思考偶发 layer 38/39 超时竞态，待 v0.7.2 根治 |
| 3 | `3_ext_strata` | ⚡ **零超时实战均速总王 134.8 t/s** | ✅ RTX 30/40/50 通用 | ≥ 16 GiB | ≥ 7.0 GiB | 6,503 MiB | 7.7–8.1 GiB | 32G 机最不易爆的极限档，但请确保散热良好（长码瞬时峰 138W） |
| 4 | `4_ext_basalt` | 🔥 **单题峰值 189.3 t/s＆20K 读题王** | ⚠️ **仅 RTX 50 Blackwell sm_120+** | ≥ 21 GiB ⚠️ | ≥ 7.3 GiB | 6,895 MiB | 3.5–4.0 GiB | **高压极限档！** 不关重型浏览器/仿真器直接启动极易爆内存或换页掉速！189.3 t/s 为测试峰值，勿盲目常驻 |
| 5 | `5_ctx_1m` | 📖 **原生 1M 百万字零读盘写作冠军** | ✅ RTX 30/40/50 通用 | ≥ 21 GiB ⚠️ | ≥ 7.2 GiB | 6,711 MiB | 2.96 GiB（吃满 961K 后） | **绝不可调小 `--vram-reserve-mib 1856`**，否则 8G 卡撞 WDDM 悬崖掉速 −88% 至 8 t/s |
| 5b | `5b_ctx_512k` | 🎁 **彩蛋子档・512K int8 高速写作甜点** | ✅ RTX 30/40/50 通用 | ≥ 19 GiB | ≥ 7.2 GiB | 6,803 MiB | 3.5–4.1 GiB | 解码 71.8 t/s（1M 的 2 倍），冷 PF 1,442 t/s |
| 6 | `6_human_q4` | 🆕 **人类对话专供・4-bit 高智商零超时版** | ✅ RTX 30/40/50 通用 | ≥ 20 GiB | ≥ 7.0 GiB | 6,635 MiB | 3.55 GiB | 必设 `STRATA_RESIDENT_PIN=0` 破 Windows 14.5G 页锁墙！需同时开 GPU 应用可把 `--vram-reserve-mib` 调高至 896 或 1024（速度仍有 ~92–100 t/s） |

> **选型一句话：1–5 是「给云端模型打下手」的档位，6 才是「自己聊」的档位。**
>
> 3-bit 家族（`GSQ-RCO-IQ3_XXS` / `UD-IQ3_XXS`）在知识密度上确实比 4-bit 薄一层 —— 30 题硬核里有 6 题属于边界题，会飘。**但如果你觉得 1–5 的智力不够跟自己对话，不必急着判它死刑，换个用法它反而更划算：**
>
> - **当「本地预处理员」用**：批量摘要、信息抽取、分类打标、翻译、格式转换、长文档切分、给云端模型先打草稿 —— 这类任务对「知识深度」几乎没要求，对「便宜、不占额度、能吞吐」要求极高。本地跑 100 t/s 处理完，只把结果丢给云模型做最后一步，API 额度能省一大截。
> - **要跟自己对话、写正经东西、做判断题 —— 用 `6_human_q4`**（`UD-IQ4_XS`，真 4-bit，30 题严格 89.7%，速度 ~92–107 t/s）。多花 4.6 GB 硬盘，换的是你不用因为一句「它好像没听懂」反复重问。
>
> 一台 8 GB 的卡同时当好「吞吐工人」和「聪明同事」不现实 —— 所以这里拆成六套 profile，而不是一套通吃。

---

## 📋 各模式实测数据摘要

### `1_std_strata` — 缺省日常多任务
- **配方**：Strata 0.1.77 + GSQ-RCO-IQ3_XXS（15.54GB, 专家 11.28G）+ 阿里 1207 新 Q2 MTP（106K 词表），128K int8, PIN=1 11.5G, resv 896, w6, adapt-async 1, lazy_load + 300s 归零
- **实测**：Prose 92.5 t/s（散文冠军）、Code 107.7 t/s、SVG 鹈鹕 132.4 t/s、0 超时、0 SSD 读盘、69–70°C / 104–106W

### `2_std_basalt` — 最高智商（仅 RTX 50）
- **配方**：Basalt 0.7.1 + NVFP4（专家 16.9G）+ MTP 106K（spec 8, adapt 1/12/0.85, w11, resv 896），128K int8 Elastic
- **实测**：30 题 27/30（90.0%，严格 93.1%，数学 8/8）、均速 107.5 t/s、20K 解码 102.3 t/s、20K 读题 5,294 t/s、68–69°C / 98.5–105.9W

### `3_ext_strata` — 零超时均速总王（全显卡通用）
- **配方**：Strata 0.1.77 + GSQ-RCO-IQ3_XXS + 官方 DFlash2（conf 0.50, spec 6），128K int8, PIN=1 11.5G, resv 448, w6, adapt-async 1
- **实测**：30 题总均速 134.8 t/s（全场第一, 214.1s）、单题峰值 169.7 t/s、Code 126.8 t/s、工具 7/7（100%）、0 超时、SVG 鹈鹕 143.5 t/s、68–71°C / 102–105W

### `4_ext_basalt` — 单题峰值王（仅 RTX 50）
- **配方**：Basalt 0.7.1 + NVFP4 + DFlash2（spec 5, resv 1152, adapt 64/64/0.70, w11），128K int8 Elastic
- **实测**：单题峰值 189.3 t/s（M07）、持续爆发 M03 6,442 tok / 35.1s 均速 185.9 t/s、30 题均速 133.6 t/s、20K 读题 5,948 t/s（冠军）、68–69°C / 95.8–98.8W

### `5_ctx_1m` — 原生 1M 百万字零读盘
- **配方**：Strata 0.1.77 + GSQ-RCO-IQ3_XXS + 1207 Q2 MTP，原生 1M（1,048,576）q4_0 KV（5.63G），resv 1856, pf 1024, res 11.5G, PIN=0, w6, adapt-async 1
- **实测**：961,929 tok（108.7 万中文本）8/8 命中、0/3 幻觉、9/9 续写（TTFT 2.20s, 99.9% 重用）、解码 34.9–37.3 t/s、冷 PF 577.2 t/s、1M 30 题智商 26/30（86.7%）、0 SSD 专家读盘、56–62°C / 52–64W

### `5b_ctx_512k` — 彩蛋子档
- **配方**：同上改 512K int8 KV, resv 640, PIN=0
- **实测**：496,300 tok（56.1 万字）8/8 命中、0/3 幻觉、解码 71.8 t/s（1M 的 2 倍）、冷 PF 1,442 t/s、暖 TTFT 1.86s

### `6_human_q4` — 🆕 人类对话专供
- **配方**：Strata 0.1.77 + Unsloth UD-IQ4_XS（4-bit, 主档 20.52GB, 专家 16.25G）+ 1207 Q2 MTP（106K 词表），128K int8, PIN=0 16.2G, resv 448, w6, adapt-async 1, lazy_load + 300s 归零
- **实测**：Code 108.2 t/s、中文散文 89.1 t/s（比 Basalt NVFP4 更快！）、Q1 逻辑 117.4 t/s、20K 解码 96.8 t/s、16K/20K 读题 2,289 t/s、30 题智商 27/30（90.0%，严格 89.7%）、0 SSD 读盘、0 超时、70°C / 112W

---

## 🚀 快速上手（切换器 & 路径配置）

### Step 1：填写模型路径

编辑 `mode_switcher/modes_registry.json` 与 `mode_switcher/profiles/*.json`，将所有路径占位符（`<MODELS_DIR>`、`<STRATA_TERMINAL_DIR>`、`<STRATA_ENGINE_CUDA13_DIR>`、`<BASALT_DIR>`、`<STRATA_LOG_DIR>`）替换为你本机实际路径。

```
mode_switcher/
├── modes_registry.json      ← 6+1 模式定义（含路径占位符）
├── profiles/                ← 各模式的启动参数 JSON
│   ├── 1_std_strata.json
│   ├── 2_std_basalt.json
│   ├── ...
│   └── 6_human_q4.json
├── switch_mode.ps1          ← PowerShell 一键切换
├── stop_all.ps1             ← 零显存归零
└── qwen4_mode_switcher.py   ← Python 切换器（内置空闲 RAM/VRAM 自动预警！）
```

### Step 2：启动模式

**PowerShell 方式：**
```powershell
.\mode_switcher\switch_mode.ps1 -Mode 1_std_strata
```

**Python 方式（含内置启动前空闲内存自动预警）：**
```bash
python mode_switcher/qwen4_mode_switcher.py list
python mode_switcher/qwen4_mode_switcher.py status
python mode_switcher/qwen4_mode_switcher.py switch --mode 3_ext_strata
python mode_switcher/qwen4_mode_switcher.py switch --mode 6_human_q4 --eager
```

> Python 切换器会在启动前自动侦测当前空闲 RAM 与 VRAM，若低于该模式的安全门槛会在 `stderr` 与回传 JSON `safety_warnings` 印出醒目警告，提醒你先关闭重网页／游戏以防爆内存或 SSD 读盘掉速。

### Step 3：停止并释放所有资源

```powershell
.\mode_switcher\stop_all.ps1
```

运行后 GPU 显存归零、背景进程全部清除。

---

## 🔧 五大实证调参铁律

以下五条规则是从 8GB + 32GB 实测反复踩坑中提炼出的**不可妥协原则**：

| # | 铁律 | 实测根因说明 |
|:--|:--|:--|
| 1 | **`STRATA_KV_GROW=0` + `--kv-resident 20480`** | 打开 `KV_GROW=1` 会让 GPU 专家槽位直接腰斩（`1,465 → 670`），速度腰斩至 `75.8 t/s`。 |
| 2 | **`--adapt-async 1` + `--pool-workers 6`** | Strata 常驻 RAM 模式下拿掉 `adapt-async` 会退回同步阻塞（散文掉 `-12.6 t/s`）；8P 核 CPU 需留 1 核给主线程，`w6` 最稳，`w10` 反而超线程互抢。 |
| 3 | **Strata DFlash2 必设 `--draft-conf 0.50`** | 8GB 卡有 ~15% 专家在 RAM，缺省 `0.35` 过多无效长草稿会拖慢 CPU 验证（`105.3` vs `126.8 t/s`，差 `-21.5 t/s`）。 |
| 4 | **1M 模式：`--vram-reserve-mib 1856` + `--prefill 1024` + `--kv q4_0`** | `resv 640` 会让 8G 卡撞爆 WDDM 悬崖（掉速 `-88%` 至 `8 t/s`）；`resv 1600` 会把 prefill 缩成 512 块慢 33%；`q4_0` KV 仅占 `5.63 GiB`，是 32G 笔电 1M 实现 **0 SSD 读盘** 的唯一解。 |
| 5 | **4-bit Q4 (`6_human_q4`) 必设 `STRATA_RESIDENT_PIN=0` + `16.2G`** | Windows 32G 系统页锁内存天花板约 `14.5 GiB`；4-bit 专家 `16.25 GiB` 强行锁页会锁死 `adapt-async` 并退回狂读 SSD `50GB`！改 `PIN=0` 后立刻翻身破 `108 t/s`、0 读盘。 |

---

## 📁 仓库目录导览

- **`README.md`**（本文档）：给人类玩家的总览、免责声明、内存安全表与 FAQ
- **`AGENTS.md`**：专门给 **AI Coding Agents / MCP 客户端** 的决策树、内存安全闸门与自动化协议
- **`REPRODUCE.md`**：从零复刻我们全部数据的完整操作步骤（含系统调优、模型清单与四大题库指令）
- **`mode_switcher/`**：6+1 模式一键切换器（`qwen4_mode_switcher.py`、`modes_registry.json`、`profiles/*.json`、`switch_mode.ps1`、`stop_all.ps1`）
- **`mcp_bridge/`**：零依赖 Python MCP Server（`server.py`）＋ Agent Skill（`SKILL.md`）
- **`bench_suite/`**：完整开源评测脚本与题库（`hard_bench_30.py` 30 题高难度自动单测题库、`bench_runner.py`、`longctx_probe.py` 1M 8 针 3 陷阱小说测试、`run_5champions_pelican20.py` 20 时代交互鹈鹕测试、`enable_large_pages.ps1`）
- **`results/`**：全部脱敏后的实测总结（`BENCHMARK_SUMMARY.md`）、题库说明（`TEST_SPEC_AND_QUESTIONS.md`）、各阶段详测报告（`reports/`）、原始跑分 JSON（`json/`）、高清对比图表（`charts/`）与鹈鹕对比合集（`pelican/`）

---

## ❓ 常见问题 FAQ（回应社群最关心的 3 个量化与精度问题）

### Q1：3-bit (`GSQ-RCO-IQ3_XXS`) 和 `NVFP4` 量化会导致智力衰退吗？退了多少？
- **会轻微衰退，但远没到「变笨」；4-bit 与 3-bit 在硬核细节题确实差约 `3.3%～6.9%`。**
- **我们本机《30 题高难度智商横评》（统一 `temp=0.0`, `effort=low`, `128K`）**：
  - `Basalt NVFP4 + MTP`：**`27/30 (90.0%)`**（29 题严格无歧义 **`93.1%`**，数学 `8/8`）
  - `Strata UD-IQ4_XS (4-bit) + MTP`：**`27/30 (90.0%)`**（29 题严格 **`89.7%`**，写码／工具／纯中文追平 NVFP4）
  - `Strata GSQ-RCO-IQ3_XXS + 1207 MTP`（`HB13`，即使在 `1M + q4_0 KV` 下）：**`26/30 (86.7%)`**（比 4-bit 仅低 1 题 / `-3.3%`）
  - `Strata UD-IQ3_XXS + MTP`：`26/30 (86.7%)`（29 题严格 **`86.2%`**，在 DAG 关键路径与中文成语三重否定翻车）
- **官方参考基准**：ISTA-DASLab 官方 5 榜（`xhigh` 思考）显示 `GSQ-RCO-IQ3_XXS` 达到 BF16 原版的 **`100.2%`**（AIME25 `95.0`、GPQA-D `87.54`、LCB v6 `71.24`、DeepSWE `63.7`）；但实战低思考下 3-bit 长篇中文偶尔会夹杂零星英文单字（靠 system prompt 可压制）。
- **选型建议**：给 **AI 子进程调用／日常多任务／原生 1M** 放心用 3-bit（`1_std_strata` / `3_ext_strata` / `5_ctx_1m`）；给 **人类深度对话／精修写作与硬核写码** 优先选 4-bit（`6_human_q4` 全显卡通用，或 50 系专属 `2_std_basalt`）！

### Q2：`GSQ-RCO-IQ3_XXS` 对比 Unsloth 的 `UD-IQ3_S` 怎么样？
- *(诚实声明：我们本机实测了 `GSQ-RCO-IQ3_XXS`、`UD-IQ3_XXS` 与 `UD-IQ4_XS`，未单独下载跑分 `UD-IQ3_S`。)*
- **体积差异**：`GSQ-RCO-IQ3_XXS` 主档仅 **`15.54 GB`**（3.25 bpw，路由专家 `11.28 GiB`），比 `UD-IQ3_XXS`（`17.21 GB`）瘦 `1.67 GB`、比 `UD-IQ3_S`（`18.29 GB`）瘦整整 **`2.75 GB`**。
- **8+32G 实测结果**：`GSQ-RCO-IQ3_XXS` 凭借体积优势与动态梯度配位，比 `UD-IQ3_XXS` 在 8G 卡上多塞进大量 GPU 专家槽位，速度直接快 **`~18%`**（写作 `92.5` vs `77.9 t/s`）、多留 `1.2 GiB` RAM，且能 0 读盘撑起原生 1M。
- 因此在 8+32G 机器上，`UD-IQ3_S (18.29 GB)` 位置较尴尬：**要极速／省内存／1M 直接选 `GSQ-RCO-IQ3_XXS`；要精度不如直接再多加 2.2 GB 上 4-bit 的 `UD-IQ4_XS`（本包 `6_human_q4`）！**

### Q3：`NVFP4` 和 `Q4`（`UD-IQ4_XS` / `UD-Q4_K_XL`）质量差别大吗？
- **整体差距很小，同属 4-bit 第一梯队，主要是「小幅偏科＋硬件取向不同」。**
- **我们 30 题硬核同测**：`Basalt NVFP4`（`27/30`, 严格 `93.1%`）与 `Strata UD-IQ4_XS`（`27/30`, 严格 `89.7%`）只差 1 题边界题，写码、工具、纯中文 6 题几乎打平。
- **底层对标 BF16 精度**：Basalt 官方 20.5 万行精测显示，经过 GPTQ 误差反馈校准且解码保持 16-bit 启动值的 `NVFP4`，**写码（Top-1 `97.63%`, KLD `0.0144`）与推理（Top-1 `97.76%`, KLD `0.0188`）几乎无损**，但多语言／中文闲聊偏移略高（KLD `0.1273`, Top-1 `91.18%`）；而更高位宽的 GGUF `UD-Q4_K_XL`（`24.72 GB`, ~5.16 bpw）对原版文风贴合更紧，但对 32G 电脑内存压力极大。
- **实战选型**：**RTX 50 系**追求极致长文读题（`5,294–5,948 t/s`）选 **Basalt NVFP4**；**RTX 30/40 系、Mac 或看重中文写作速度与 100% 零超时稳定**，选 **`6_human_q4` (`UD-IQ4_XS`)** 品质完全不输！

---

## 💬 回馈与交流（欢迎实测数据砸过来）

**欢迎大家使用之后回馈。** 如果你有更好的参数组合、更快的量化方案，或者在自己的机器上跑出了不一样的数字 —— 欢迎直接开 Issue / Pull Request，把你的 benchmark 结果上传上来。

也可以到 B 站找我：**@香霖茗**，视频底下留言或私讯都行，有问必答。

如果你觉得这个仓库对你有帮助：

- 点个 **⭐ Star** —— 真的能让更多 8G 显卡的用户找到它
- 去 <https://www.bilibili.com/video/BV1LyCazyEJx/> 给个 **三连**（按赞、投币、收藏）

> **提交实测数据时请一并附上**：GPU 型号与显存、内存容量与频率、驱动版本、引擎版本、完整启动参数。没有这些，数字没法比对，也没法复现。

---

## 🙏 致谢与授权

- 感谢 **Qwen 团队** 开源原生 1M＋MoE 奇迹 **Qwen4-35B-A3B**（Apache 2.0）。
- 致敬 **Strata**、**Basalt**、**Unsloth**、**ISTA-DASLab (GSQ-RCO)**、**RadixArk (DFlash2)** 等开源推理引擎与量化社群贡献者。
- 旧版（v1）脚本、设置与评测题库采用 **MIT License** 发布，欢迎 Star、Fork 与提交你的实机复刻数据！
