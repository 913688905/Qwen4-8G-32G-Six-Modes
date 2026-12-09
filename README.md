# 🚀 Qwen4 雙引擎極速配置包

[![GitHub stars](https://img.shields.io/github/stars/913688905/Qwen4-8G-32G-Six-Modes?style=social)](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/stargazers)
[![License: MIT](https://img.shields.io/badge/License-MIT-3DA639.svg)](LICENSE)
[![Platform](https://img.shields.io/badge/Platform-Windows%2011-0078D6?logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![Hardware](https://img.shields.io/badge/GPU-RTX%205060%208GB%20%2B%2032GB%20DDR5-76B900?logo=nvidia&logoColor=white)](https://github.com/913688905/Qwen4-8G-32G-Six-Modes)
[![Bilibili](https://img.shields.io/badge/Bilibili-185%20t%2Fs%20%E5%AF%A6%E6%B8%AC-00A1D6?logo=bilibili&logoColor=white)](https://www.bilibili.com/video/BV1LyCazyEJx/)

**8GB RTX 5060 Laptop + 32GB DDR5 筆電實測：128K 峰值 189.3 t/s ｜ 原生 1M 零讀盤 ｜ 6 大場景一鍵切換**

![Final 5 Champions Grand Dashboard](results/charts/final_5_champions_grand_dashboard.png)

![Compare 6 Cards Final 5 Champions Strip](results/pelican/compare_6_cards_final_5champions_strip.png)

> **測試平台**：NVIDIA RTX 5060 Laptop GPU（8,151 MiB, Blackwell sm_120）· Intel Core i7-13700HX · 31.72 GiB DDR5-4800 · YMTC 1TB NVMe · Windows 11 · Driver 581.42 / CUDA 13.0
> **測試日期**：2026-12-06 ~ 2026-12-09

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

## ⚠️ 重要事先聲明（請務必先讀）

> ### 📌 關於數據可重現性
> 不同機型、顯卡驅動版本、Windows 背景負載、散熱牆觸發時機、記憶體頻率皆可能導致表現差異。**請勿預期 100% 數值一致**——本倉庫所有數字為特定平台實測結果，僅供參考與復刻比對。

> ### 📌 關於極限峰值數字
> **極限模式（`3_ext_strata` / `4_ext_basalt`）的高光數字（如 `189.3 t/s`、`169.7 t/s`）來源於 30 題硬核實測中的單題峰值／爆發段落，並非所有場景的保底常態。** 請依實際任務需求與可用記憶體合理選擇模式，切勿盲目追求極限峰值！日常多工建議使用 `1_std_strata`，人類對話建議使用 `6_human_q4`。

> ### 📌 Basalt（NVFP4）顯卡限制
> **Basalt（`2_std_basalt`、`4_ext_basalt`）僅限 NVIDIA RTX 50 系列（Blackwell `sm_120+`）。**
> RTX 30 / 40 系列用戶請選用全顯卡通用的 Strata 模式：`1_std_strata`、`3_ext_strata`、`5_ctx_1m`、`6_human_q4`。

---

## 📊 核心數據躍遷對照表（基線 → 最佳實測）

| 指標 | 階段 0.5 基線 | 最佳實測 | 提升倍率 |
|:--|:--|:--|:--|
| 短中程解碼均速 | 69.9 t/s（64K） | **134.8 t/s**（HB11 30 題總均速, 128K, 0 超時） | **1.93×** |
| 單題持續爆發峰值 | 78.8 t/s | **189.3 t/s**（HB9 M07）；M03 連跑 6,442 tok / 35.1s 均速 185.9 t/s | **2.40×** |
| 中文散文解碼 | 62.7 t/s | **92.5 t/s**（S77_C, 128K） | 1.48× |
| 20K 長文讀題（Prefill） | 1,773 t/s（16K） | **5,948 t/s**（HB9）/ 5,294 t/s（HB10） | ~3.0× |
| 30 題硬核智商 | — | **最高 27/30（90.0%）**；嚴格無歧義 29 題 93.1%（Basalt NVFP4） | — |
| 原生上下文極限 | 64K | **原生 1M**（1,048,576 tok / 實吃 961,929 tok / 108.7 萬中文字 / 8/8 命中 / 0/3 幻覺） | **16×** |

---

## 🎛️ 6 大模式（＋512K 彩蛋子檔）總覽與記憶體安全表

> ⚡ **防爆記憶體提醒**：啟動前請確認空閒 RAM / VRAM 符合下表要求，否則極易爆記憶體（OOM）或觸發 SSD 換頁狂讀！

| # | 模式代號 | 定位 | 顯卡相容性 | 啟動前建議空閒 RAM | 啟動前建議空閒 VRAM | 滿載 VRAM | 滿載剩餘 RAM（32G 機） | 風險提醒 |
|:--|:--|:--|:--|:--|:--|:--|:--|:--|
| 1 | `1_std_strata` | 🟢 **預設・日常多工＆散文王** | ✅ RTX 30/40/50 通用 | ≥ 15 GiB | ≥ 6.6 GiB | 6,173 MiB | 7.7–8.0 GiB | 最寬鬆安全，適合開多網頁＋AI Agent 背景 |
| 2 | `2_std_basalt` | 🧠 **90% 全場最高智商＆讀題王** | ⚠️ **僅 RTX 50 Blackwell sm_120+** | ≥ 20 GiB | ≥ 7.2 GiB | 6,807 MiB | 3.5–3.9 GiB | 啟動前請關重網頁/遊戲；v0.7.1 極長思考偶發 layer 38/39 超時競態，待 v0.7.2 根治 |
| 3 | `3_ext_strata` | ⚡ **零超時實戰均速總王 134.8 t/s** | ✅ RTX 30/40/50 通用 | ≥ 16 GiB | ≥ 7.0 GiB | 6,503 MiB | 7.7–8.1 GiB | 32G 機最不易爆的極限檔，但請確保散熱良好（長碼瞬時峰 138W） |
| 4 | `4_ext_basalt` | 🔥 **單題峰值 189.3 t/s＆20K 讀題王** | ⚠️ **僅 RTX 50 Blackwell sm_120+** | ≥ 21 GiB ⚠️ | ≥ 7.3 GiB | 6,895 MiB | 3.5–4.0 GiB | **高壓極限檔！** 不關重型瀏覽器/模擬器直接啟動極易爆記憶體或換頁掉速！189.3 t/s 為測試峰值，勿盲目常駐 |
| 5 | `5_ctx_1m` | 📖 **原生 1M 百萬字零讀盤寫作冠軍** | ✅ RTX 30/40/50 通用 | ≥ 21 GiB ⚠️ | ≥ 7.2 GiB | 6,711 MiB | 2.96 GiB（吃滿 961K 後） | **絕不可調小 `--vram-reserve-mib 1856`**，否則 8G 卡撞 WDDM 懸崖掉速 −88% 至 8 t/s |
| 5b | `5b_ctx_512k` | 🎁 **彩蛋子檔・512K int8 高速寫作甜點** | ✅ RTX 30/40/50 通用 | ≥ 19 GiB | ≥ 7.2 GiB | 6,803 MiB | 3.5–4.1 GiB | 解碼 71.8 t/s（1M 的 2 倍），冷 PF 1,442 t/s |
| 6 | `6_human_q4` | 🆕 **人類對話專供・4-bit 高智商零超時版** | ✅ RTX 30/40/50 通用 | ≥ 20 GiB | ≥ 7.0 GiB | 6,635 MiB | 3.55 GiB | 必設 `STRATA_RESIDENT_PIN=0` 破 Windows 14.5G 頁鎖牆！需同時開 GPU 應用可把 `--vram-reserve-mib` 調高至 896 或 1024（速度仍有 ~92–100 t/s） |

---

## 📋 各模式實測數據摘要

### `1_std_strata` — 預設日常多工
- **配方**：Strata 0.1.77 + GSQ-RCO-IQ3_XXS（15.54GB, 專家 11.28G）+ 阿里 1207 新 Q2 MTP（106K 詞表），128K int8, PIN=1 11.5G, resv 896, w6, adapt-async 1, lazy_load + 300s 歸零
- **實測**：Prose 92.5 t/s（散文冠軍）、Code 107.7 t/s、SVG 鵜鶘 132.4 t/s、0 超時、0 SSD 讀盤、69–70°C / 104–106W

### `2_std_basalt` — 最高智商（僅 RTX 50）
- **配方**：Basalt 0.7.1 + NVFP4（專家 16.9G）+ MTP 106K（spec 8, adapt 1/12/0.85, w11, resv 896），128K int8 Elastic
- **實測**：30 題 27/30（90.0%，嚴格 93.1%，數學 8/8）、均速 107.5 t/s、20K 解碼 102.3 t/s、20K 讀題 5,294 t/s、68–69°C / 98.5–105.9W

### `3_ext_strata` — 零超時均速總王（全顯卡通用）
- **配方**：Strata 0.1.77 + GSQ-RCO-IQ3_XXS + 官方 DFlash2（conf 0.50, spec 6），128K int8, PIN=1 11.5G, resv 448, w6, adapt-async 1
- **實測**：30 題總均速 134.8 t/s（全場第一, 214.1s）、單題峰值 169.7 t/s、Code 126.8 t/s、工具 7/7（100%）、0 超時、SVG 鵜鶘 143.5 t/s、68–71°C / 102–105W

### `4_ext_basalt` — 單題峰值王（僅 RTX 50）
- **配方**：Basalt 0.7.1 + NVFP4 + DFlash2（spec 5, resv 1152, adapt 64/64/0.70, w11），128K int8 Elastic
- **實測**：單題峰值 189.3 t/s（M07）、持續爆發 M03 6,442 tok / 35.1s 均速 185.9 t/s、30 題均速 133.6 t/s、20K 讀題 5,948 t/s（冠軍）、68–69°C / 95.8–98.8W

### `5_ctx_1m` — 原生 1M 百萬字零讀盤
- **配方**：Strata 0.1.77 + GSQ-RCO-IQ3_XXS + 1207 Q2 MTP，原生 1M（1,048,576）q4_0 KV（5.63G），resv 1856, pf 1024, res 11.5G, PIN=0, w6, adapt-async 1
- **實測**：961,929 tok（108.7 萬中文字）8/8 命中、0/3 幻覺、9/9 續寫（TTFT 2.20s, 99.9% 重用）、解碼 34.9–37.3 t/s、冷 PF 577.2 t/s、1M 30 題智商 26/30（86.7%）、0 SSD 專家讀盤、56–62°C / 52–64W

### `5b_ctx_512k` — 彩蛋子檔
- **配方**：同上改 512K int8 KV, resv 640, PIN=0
- **實測**：496,300 tok（56.1 萬字）8/8 命中、0/3 幻覺、解碼 71.8 t/s（1M 的 2 倍）、冷 PF 1,442 t/s、暖 TTFT 1.86s

### `6_human_q4` — 🆕 人類對話專供
- **配方**：Strata 0.1.77 + Unsloth UD-IQ4_XS（4-bit, 主檔 20.52GB, 專家 16.25G）+ 1207 Q2 MTP（106K 詞表），128K int8, PIN=0 16.2G, resv 448, w6, adapt-async 1, lazy_load + 300s 歸零
- **實測**：Code 108.2 t/s、中文散文 89.1 t/s（比 Basalt NVFP4 更快！）、Q1 邏輯 117.4 t/s、20K 解碼 96.8 t/s、16K/20K 讀題 2,289 t/s、30 題智商 27/30（90.0%，嚴格 89.7%）、0 SSD 讀盤、0 超時、70°C / 112W

---

## 🚀 快速上手（切換器 & 路徑配置）

### Step 1：填寫模型路徑

編輯 `mode_switcher/modes_registry.json` 與 `mode_switcher/profiles/*.json`，將所有路徑佔位符（`<MODELS_DIR>`、`<STRATA_TERMINAL_DIR>`、`<STRATA_ENGINE_CUDA13_DIR>`、`<BASALT_DIR>`、`<STRATA_LOG_DIR>`）替換為你本機實際路徑。

```
mode_switcher/
├── modes_registry.json      ← 6+1 模式定義（含路徑佔位符）
├── profiles/                ← 各模式的啟動參數 JSON
│   ├── 1_std_strata.json
│   ├── 2_std_basalt.json
│   ├── ...
│   └── 6_human_q4.json
├── switch_mode.ps1          ← PowerShell 一鍵切換
├── stop_all.ps1             ← 零顯存歸零
└── qwen4_mode_switcher.py   ← Python 切換器（內建空閒 RAM/VRAM 自動預警！）
```

### Step 2：啟動模式

**PowerShell 方式：**
```powershell
.\mode_switcher\switch_mode.ps1 -Mode 1_std_strata
```

**Python 方式（含內建啟動前空閒記憶體自動預警）：**
```bash
python mode_switcher/qwen4_mode_switcher.py list
python mode_switcher/qwen4_mode_switcher.py status
python mode_switcher/qwen4_mode_switcher.py switch --mode 3_ext_strata
python mode_switcher/qwen4_mode_switcher.py switch --mode 6_human_q4 --eager
```

> Python 切換器會在啟動前自動偵測當前空閒 RAM 與 VRAM，若低於該模式的安全門檻會在 `stderr` 與回傳 JSON `safety_warnings` 印出醒目警告，提醒你先關閉重網頁／遊戲以防爆記憶體或 SSD 讀盤掉速。

### Step 3：停止並釋放所有資源

```powershell
.\mode_switcher\stop_all.ps1
```

執行後 GPU 顯存歸零、背景進程全部清除。

---

## 🔧 五大實證調參鐵律

以下五條規則是從 8GB + 32GB 實測反覆踩坑中提煉出的**不可妥協原則**：

| # | 鐵律 | 實測根因說明 |
|:--|:--|:--|
| 1 | **`STRATA_KV_GROW=0` + `--kv-resident 20480`** | 開啟 `KV_GROW=1` 會讓 GPU 專家槽位直接腰斬（`1,465 → 670`），速度腰斬至 `75.8 t/s`。 |
| 2 | **`--adapt-async 1` + `--pool-workers 6`** | Strata 常駐 RAM 模式下拿掉 `adapt-async` 會退回同步阻塞（散文掉 `-12.6 t/s`）；8P 核 CPU 需留 1 核給主執行緒，`w6` 最穩，`w10` 反而超線程互搶。 |
| 3 | **Strata DFlash2 必設 `--draft-conf 0.50`** | 8GB 卡有 ~15% 專家在 RAM，預設 `0.35` 過多無效長草稿會拖慢 CPU 驗證（`105.3` vs `126.8 t/s`，差 `-21.5 t/s`）。 |
| 4 | **1M 模式：`--vram-reserve-mib 1856` + `--prefill 1024` + `--kv q4_0`** | `resv 640` 會讓 8G 卡撞爆 WDDM 懸崖（掉速 `-88%` 至 `8 t/s`）；`resv 1600` 會把 prefill 縮成 512 塊慢 33%；`q4_0` KV 僅佔 `5.63 GiB`，是 32G 筆電 1M 實現 **0 SSD 讀盤** 的唯一解。 |
| 5 | **4-bit Q4 (`6_human_q4`) 必設 `STRATA_RESIDENT_PIN=0` + `16.2G`** | Windows 32G 系統頁鎖記憶體天花板約 `14.5 GiB`；4-bit 專家 `16.25 GiB` 強行鎖頁會鎖死 `adapt-async` 並退回狂讀 SSD `50GB`！改 `PIN=0` 後立刻翻身破 `108 t/s`、0 讀盤。 |

---

## 📁 倉庫目錄導覽

- **`README.md`**（本文件）：給人類玩家的總覽、免責聲明、記憶體安全表與 FAQ
- **`AGENTS.md`**：專門給 **AI Coding Agents / MCP 客戶端** 的決策樹、記憶體安全閘門與自動化協議
- **`REPRODUCE.md`**：從零復刻我們全部數據的完整操作步驟（含系統調優、模型清單與四大題庫指令）
- **`mode_switcher/`**：6+1 模式一鍵切換器（`qwen4_mode_switcher.py`、`modes_registry.json`、`profiles/*.json`、`switch_mode.ps1`、`stop_all.ps1`）
- **`mcp_bridge/`**：零依賴 Python MCP Server（`server.py`）＋ Agent Skill（`SKILL.md`）
- **`bench_suite/`**：完整開源評測腳本與題庫（`hard_bench_30.py` 30 題高難度自動單測題庫、`bench_runner.py`、`longctx_probe.py` 1M 8 針 3 陷阱小說測試、`run_5champions_pelican20.py` 20 時代互動鵜鶘測試、`enable_large_pages.ps1`）
- **`results/`**：全部脫敏後的實測總結（`BENCHMARK_SUMMARY.md`）、題庫說明（`TEST_SPEC_AND_QUESTIONS.md`）、各階段詳測報告（`reports/`）、原始跑分 JSON（`json/`）、高清對比圖表（`charts/`）與鵜鶘對比合集（`pelican/`）

---

## ❓ 常見問題 FAQ（回應社群最關心的 3 個量化與精度問題）

### Q1：3-bit (`GSQ-RCO-IQ3_XXS`) 和 `NVFP4` 量化會導致智力衰退嗎？退了多少？
- **會輕微衰退，但遠沒到「變笨」；4-bit 與 3-bit 在硬核細節題確實差約 `3.3%～6.9%`。**
- **我們本機《30 題高難度智商橫評》（統一 `temp=0.0`, `effort=low`, `128K`）**：
  - `Basalt NVFP4 + MTP`：**`27/30 (90.0%)`**（29 題嚴格無歧義 **`93.1%`**，數學 `8/8`）
  - `Strata UD-IQ4_XS (4-bit) + MTP`：**`27/30 (90.0%)`**（29 題嚴格 **`89.7%`**，寫碼／工具／純中文追平 NVFP4）
  - `Strata GSQ-RCO-IQ3_XXS + 1207 MTP`（`HB13`，即使在 `1M + q4_0 KV` 下）：**`26/30 (86.7%)`**（比 4-bit 僅低 1 題 / `-3.3%`）
  - `Strata UD-IQ3_XXS + MTP`：`26/30 (86.7%)`（29 題嚴格 **`86.2%`**，在 DAG 關鍵路徑與中文成語三重否定翻車）
- **官方參考基準**：ISTA-DASLab 官方 5 榜（`xhigh` 思考）顯示 `GSQ-RCO-IQ3_XXS` 達到 BF16 原版的 **`100.2%`**（AIME25 `95.0`、GPQA-D `87.54`、LCB v6 `71.24`、DeepSWE `63.7`）；但實戰低思考下 3-bit 長篇中文偶爾會夾雜零星英文單字（靠 system prompt 可壓制）。
- **選型建議**：給 **AI 子程序調用／日常多工／原生 1M** 放心用 3-bit（`1_std_strata` / `3_ext_strata` / `5_ctx_1m`）；給 **人類深度對話／精修寫作與硬核寫碼** 優先選 4-bit（`6_human_q4` 全顯卡通用，或 50 系專屬 `2_std_basalt`）！

### Q2：`GSQ-RCO-IQ3_XXS` 對比 Unsloth 的 `UD-IQ3_S` 怎麼樣？
- *(誠實聲明：我們本機實測了 `GSQ-RCO-IQ3_XXS`、`UD-IQ3_XXS` 與 `UD-IQ4_XS`，未單獨下載跑分 `UD-IQ3_S`。)*
- **體積差異**：`GSQ-RCO-IQ3_XXS` 主檔僅 **`15.54 GB`**（3.25 bpw，路由專家 `11.28 GiB`），比 `UD-IQ3_XXS`（`17.21 GB`）瘦 `1.67 GB`、比 `UD-IQ3_S`（`18.29 GB`）瘦整整 **`2.75 GB`**。
- **8+32G 實測結果**：`GSQ-RCO-IQ3_XXS` 憑藉體積優勢與動態梯度配位，比 `UD-IQ3_XXS` 在 8G 卡上多塞進大量 GPU 專家槽位，速度直接快 **`~18%`**（寫作 `92.5` vs `77.9 t/s`）、多留 `1.2 GiB` RAM，且能 0 讀盤撐起原生 1M。
- 因此在 8+32G 機器上，`UD-IQ3_S (18.29 GB)` 位置較尷尬：**要極速／省記憶體／1M 直接選 `GSQ-RCO-IQ3_XXS`；要精度不如直接再多加 2.2 GB 上 4-bit 的 `UD-IQ4_XS`（本包 `6_human_q4`）！**

### Q3：`NVFP4` 和 `Q4`（`UD-IQ4_XS` / `UD-Q4_K_XL`）質量差別大嗎？
- **整體差距很小，同屬 4-bit 第一梯隊，主要是「小幅偏科＋硬體取向不同」。**
- **我們 30 題硬核同測**：`Basalt NVFP4`（`27/30`, 嚴格 `93.1%`）與 `Strata UD-IQ4_XS`（`27/30`, 嚴格 `89.7%`）只差 1 題邊界題，寫碼、工具、純中文 6 題幾乎打平。
- **底層對標 BF16 精度**：Basalt 官方 20.5 萬行精測顯示，經過 GPTQ 誤差反饋校準且解碼保持 16-bit 啟動值的 `NVFP4`，**寫碼（Top-1 `97.63%`, KLD `0.0144`）與推理（Top-1 `97.76%`, KLD `0.0188`）幾乎無損**，但多語言／中文閒聊偏移略高（KLD `0.1273`, Top-1 `91.18%`）；而更高位寬的 GGUF `UD-Q4_K_XL`（`24.72 GB`, ~5.16 bpw）對原版文風貼合更緊，但對 32G 電腦記憶體壓力極大。
- **實戰選型**：**RTX 50 系**追求極致長文讀題（`5,294–5,948 t/s`）選 **Basalt NVFP4**；**RTX 30/40 系、Mac 或看重中文寫作速度與 100% 零超時穩定**，選 **`6_human_q4` (`UD-IQ4_XS`)** 品質完全不輸！

---

## 💬 回饋與交流（歡迎實測資料砸過來）

**歡迎大家使用之後回饋。** 如果你有更好的參數組合、更快的量化方案，或者在自己的機器上跑出了不一樣的數字 —— 歡迎直接開 Issue / Pull Request，把你的 benchmark 結果上傳上來。

也可以到 B 站找我：**@香霖茗**，影片底下留言或私訊都行，有問必答。

如果你覺得這個倉庫對你有幫助：

- 點個 **⭐ Star** —— 真的能讓更多 8G 顯卡的用戶找到它
- 去 <https://www.bilibili.com/video/BV1LyCazyEJx/> 給個 **三連**（按讚、投幣、收藏）

> **提交實測資料時請一併附上**：GPU 型號與顯存、記憶體容量與頻率、驅動版本、引擎版本、完整啟動參數。沒有這些，數字沒法比對，也沒法復現。

---

## 🙏 致謝與授權

- 感謝 **Qwen 團隊** 開源原生 1M＋MoE 奇蹟 **Qwen4-35B-A3B**（Apache 2.0）。
- 致敬 **Strata**、**Basalt**、**Unsloth**、**ISTA-DASLab (GSQ-RCO)**、**RadixArk (DFlash2)** 等開源推理引擎與量化社群貢獻者。
- 本倉庫所有腳本、設定與評測題庫採用 **MIT License** 釋出，歡迎 Star、Fork 與提交你的實機復刻數據！
