# Phase 0.5｜現役基線（Strata 0.1.74 + UD-IQ3_XXS）實測數據報告

> **測試時間**：2026-12-07 22:48 ｜ **測試組 ID**：`P0_v0_baseline`
> **測試目的**：作為後續所有升級、長上下文、量化與引擎切換的「0 號統一基準對照組」。

---

## 一、環境與壓縮／KV 配置總覽

| 項目 | 實測配置與狀態 |
| :--- | :--- |
| **硬體平台** | RTX 5060 Laptop 8GB (`sm_120`, Driver 581.42 / CUDA 13.0) + i7-13700HX (8P+8E) + 31.72 GiB DDR5-4800 |
| **推理引擎** | Strata `0.2.27`（`strata-q4-lite 0.1.74` / control `0.1.74.4`） |
| **模型與壓縮方式** | Unsloth **`UD-IQ3_XXS`**（主幹 `trunk40-UD-IQ3_XXS.gguf` 16.73 GB + 共用 PLE `00002-of-00002.gguf` 11.52 GB） |
| **草稿加速機制** | 本機 **`Q2_0 (S2)` MTP**（`mtp-rt-q2\`，顯存僅佔 **`328 MiB`**）+ `--spec 4`（無 `draft_vocab.bin`、無 `suffix-draft`） |
| **上下文視窗** | **`64K`**（`--max-context 65536`） |
| **KV 快取設定與實際佔用** | **`int8`** 量化 ＋ `--kv-resident 16384`（實證此參數強制關閉 `--kv-grow`，並額外鎖住 **`0.64 GiB`** 系統記憶體作 KV streaming 備援） |
| **專家分層快取** | GPU 常駐 **`1,150 slots`**（`1.48 GiB` VRAM）｜RAM 頁鎖常駐 **`12.98 GiB`**｜CPU Pool Workers **`7`**（auto） |
| **隱藏限制實證** | 原設定含 `"reasoning_budget_tokens": 1024`，本輪 8 題中有 **4 題被硬截斷思考鏈**（`speed_code`、`Q1 邏輯`、`Q2 除錯`、`鵜鶘 SVG` 均出現 `I have thought about this long enough`） |

---

## 二、速度、硬體與智力實測數據

| 指標類別 | 測項 | 實測結果 | 備註 |
| :--- | :--- | :---: | :--- |
| **載入速度** | 冷啟動完整載入時間 | **`18.57 s`** | 含 GPU 槽位預載 + 12.98 GiB RAM 頁鎖 |
| **Decode 速度** | 程式碼生成（Code） | **`69.9 tok/s`** | MTP 接受率 `74.2%`（492/663）、GPU 專家命中 `67.1%` |
| **Decode 速度** | 中文奇幻小說（Prose） | **`62.7 tok/s`** | MTP 接受率 `63.7%` |
| **Decode 速度** | 鵜鶘騎車 SVG 生成 | **`79.1 tok/s`** | 總耗時 `43.09 s`，輸出完整 `4,889 B` SVG |
| **Prefill 速度** | 4K 長文（5,324 tok） | **`1,457.7 tok/s`** | 單針 `RB-8942-K` 命中 ✅ |
| **Prefill 速度** | 16K 長文（20,414 tok） | **`1,773.0 tok/s`** | 跨段三伏筆 + 兩處矛盾全中 ✅ |
| **智力評分** | **標準四維總分** | **`100 / 100`** | Q1 邏輯數學 `25/25`｜Q2 除錯單測 `25/25`｜Q3 嚴格 JSON `25/25`｜Q4 16K 撈針 `25/25`（零拒答） |
| **硬體監控** | 顯存峰值 / 載入後空餘 | **`6,629 MiB`** / 留 `1,336 MiB` | 卸載後回落 `1,024 MiB` 桌面空載 ✅ |
| **硬體監控** | 系統 RAM 最低可用餘量 | **`4.04 GiB`** | 最高總用 `27.67 / 31.72 GiB`（引擎 RSS `15.18 GiB`） |
| **硬體監控** | 專家讀盤 / GPU 溫控功耗 | **`0 blobs` (0 MB)** / `71°C` / `99.5 W` | 註：OS 讀盤 `657.9 MB` 全為 PLE n-gram 詞表按需直讀，專家權重讀盤為 0 |

---

## 三、鵜鶘測試（影片對比基準組）

- **檔案位置**：
  - 原始 SVG：[<BENCH_DATA_DIR>\00_Phase0_現役基線對照\pelican\pelican.svg](results/00_Phase0_現役基線對照/pelican/pelican.svg)
  - 渲染 PNG：[<BENCH_DATA_DIR>\00_Phase0_現役基線對照\pelican\pelican.png](results/00_Phase0_現役基線對照/pelican/pelican.png)
  - 影片對比卡：[<BENCH_DATA_DIR>\00_Phase0_現役基線對照\pelican\pelican_card.png](results/00_Phase0_現役基線對照/pelican/pelican_card.png)（已同步備份至 `07_鵜鶘測試合集_影片對比專用\`）
- **視覺點評（9.0 / 10）**：成功畫出帶紅色小帽與顯眼橘色大嘴喉囊的鵜鶘，翅膀自然前伸握住車把，紅車架、輪輻、鏈條與雙腳踩踏板結構完整，後方還加上三道動感速度線；唯一小遺憾是受 `1024` 思考硬截斷影響，座墊與腿部連接處較簡化。

---

## 四、配套數據圖與原始檔

- **總覽儀表板圖**：[<BENCH_DATA_DIR>\00_Phase0_現役基線對照\charts\dashboard_P0_v0_baseline.png](results/00_Phase0_現役基線對照/charts/dashboard_P0_v0_baseline.png)
- **原始結果與日誌**：`<BENCH_DATA_DIR>\00_Phase0_現役基線對照\raw\P0_v0_baseline_bench_results.json`、`P0_v0_baseline_engine.log`、`P0_v0_baseline_launch_config.json`
