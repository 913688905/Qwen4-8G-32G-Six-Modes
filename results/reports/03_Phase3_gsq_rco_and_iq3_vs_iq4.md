# 階段 3｜ISTA-DASLab `GSQ-RCO IQ3_XXS` 實測避坑報告 & `UD-IQ3_XXS 128K` 冠軍對照

> **測試時間**：2026-12-07 23:55 – 2026-12-08 00:01 ｜ **引擎**：Strata `0.1.75.1 / 0.1.75.2`

---

## 一、重磅避坑實證：`ISTA-DASLab GSQ-RCO IQ3_XXS` 與 Strata `0.1.75.1` 原生不相容

1. **打包階段正常**：
   - 使用官方 `tools/qwen4_split_gguf.py` + `tools/iq_pack.py --compat-bf16` 成功產出 40 層主幹（`15.05 GB`，專家總量僅 `11.28 GiB`）與完整 Pack：[<MODELS_DIR>\strata\packs\qwen4-35b-a3b-gsq-rco-iq3_xxs](<MODELS_DIR>/strata/packs/qwen4-35b-a3b-gsq-rco-iq3_xxs)。
2. **Strata `0.1.75.1` 引擎啟動直接硬拒絕（Exit Code 1）**：
   - 原始引擎報錯日誌（見 `raw\S3A_GSQ_IQ3_128K_server.log` 第 28 行）：
     ```text
     strata generate: layer 1's experts are ?/IQ2_XXS (ggml types 29/16), which this engine has no GPU kernels for
     ```
3. **逐層 40 層核查破案（`native_experts.txt`）**：
   - 全部 40 層路由專家中，有 39 層都是 Strata 支援的 `IQ2_XXS (16) / IQ2_XS (17) / IQ3_XXS (18) / IQ3_S (21) / IQ2_S (22)`；
   - **唯獨第 1 層（`blk.1`）的 `gate/up` 權重混用了 `ggml type 29`（即 `IQ1_M`）**！
   - 而 **Strata `0.1.75.1` 並未編譯 `IQ1_M` 的 CUDA GPU 核心**，導致載入即退出。
4. **結論與影片避坑價值**：
   - 目前（Strata `0.1.75.1`）**無法**用 Strata 跑 `ISTA-DASLab GSQ-RCO IQ3_XXS`（僅能在速度約一半的 `llama.cpp` 運行，或等待 Strata 後續版本補上 `IQ1_M` 核心）。
   - 後續收尾時，這份 15.54 GB 模型檔與 15.05 GB trunk（合計 ~30.6 GB）可依你的意願決定刪除省空間或備份。

---

## 二、階段 3 補測終極收官：`UD-IQ3_XXS` vs `UD-IQ4_XS` @ `128K`（日常 vs 極限雙軌定案）

補跑完 6 組嚴格對照（涵蓋 3 種自適應換入機制 `ADAPT_OVERLAP=1` / 默認無 async / `--adapt-async 1`，與日常預留 `1024 MiB` vs 極限專調 `640 MiB`）後，**Strata `0.1.75.1` 在本機 8G+32G 的全數底牌已 100% 摸清**：

### 1. 本機 Strata `0.1.75.1` 必背新鐵律：`Resident RAM` 模式必須保留 `--adapt-async 1`
- 引擎日誌實證（`S3R2B` 第 71 行）：`strata serve: STRATA_ADAPT_FETCH is off (the resident RAM mode)`——在 32G 電腦使用的 Resident RAM 模式下，Blackwell 預設的 `ADAPT_FETCH=2` 會被自動關閉。
- 拿掉 `--adapt-async 1` 會退回同步阻塞換入，實測對兩款模型皆造成重創：
  - `UD-IQ3_XXS 128K`：`73.6 / 69.4`（`S1_128K`）→ 暴跌至 **`63.3 / 57.0 t/s`**（`S3R3`，掉 **`-10.3 / -12.4 t/s`**！）；
  - `UD-IQ4_XS 128K`：`64.7 / 68.0`（`S3R2C`）→ 跌至 `62.0 / 60.2–62.3 t/s`（`S3R2 / S3R2B`）。
- **鐵律定案**：本機所有 Strata 模式配置檔一律鎖死 **`--adapt-async 1`** ＋ **`--pool-workers 6`** ＋ **`Q2_0 MTP (328 MiB)`** ＋ **`--kv-resident 20480`**！

### 2. 日常多工 vs 純淨極限：四強核心數據總對決（全組智力 `100/100` 滿分）

| 定位與組別 | 量化與配置（皆 `128K int8 res 20K + w6 + async`） | GPU 槽位 (命中率) | Code / Prose Decode | 16K Prefill | 最低剩餘 RAM | VRAM 峰值 | GPU 溫度 / 功耗 | 檔案層讀取 / SSD 讀盤 |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **🏆 日常多工冠軍** (`S1_128K`) | **`UD-IQ3_XXS`**（清顯存前 `resv 1024 / 12.0G`） | `1,062` (`65.4%`) | `73.6 / 69.4 t/s` | `1,689` (4K) | 穩留 `6.46 GiB` | `6,489 MiB` | `61–74°C / 102.5 W` | `0 GB` 專家讀盤 |
| **🏆 日常多工升級版** (`S3V2_daily`) ★ | **`UD-IQ3_XXS`**（**轉核顯後** `resv 1024 / 12.0G`） | **`1,415` (`73.2%`)** | **`79.9 / 74.1 t/s`** | `1,271` (4K) | **穩留 `6.18–7.41 GiB`** | `6,426 MiB` | `60–73°C / 104.3 W` | **`0 blobs`!**（多 `+353` 槽、再快 `+6.3 t/s`！） |
| **🚀 極限速度封頂** (`S3V2_640`) 🏆 | **`UD-IQ3_XXS`**（**轉核顯後** `resv 640 / 12.0G`） | **`1,706` (`76.1%`)** | **`81.3 / 76.0 t/s`** 🏆 | `1,990.9 t/s` | **穩留 `4.99–7.09 GiB`** | `6,809 MiB` | `62–74°C / 111.1 W` | **`0 blobs`!**（自然碼實打實破 **81.3 t/s**、`100/100`！） |
| **🎯 4-bit 純淨讀題王** (`S3R2C/S3R2`) | **`UD-IQ4_XS`**（`resv 640 / 12.5G / async`） | `1,343` (`65.9–68.8%`) | **`64.7 / 68.0 t/s`** | **`2,159.9 t/s`** 🏆 | 壓至 `0.16–1.71 GiB` | `7,009–7,153 MiB` | **`60–70°C / 104.0 W`** | OS 快取 `0 GB` 專家讀盤（涼 `5°C`） |
| 🟡 轉核顯複驗 (`S3V2_IQ4_448`) | `UD-IQ4_XS`（轉核顯後 `resv 448 / 12.8G`） | `1,576` (`76.1%`) | `64.3 / 62.3 t/s` | `1,986` (`640`) | `5.69 GiB` | `7,006 MiB` | `59–69°C / 93.8 W` | ⚠️ RAM 略波動即觸發 `6.7–13.9 GB` SSD 讀盤（印證 32G 牆） |
| ❌ 反面教材 (`S2A`) | `UD-IQ4_XS` 日常開網頁（`RAM_KEEP=4`） | `911` (`60.0%`) | `41.4 / 44.7 t/s` | `2,053.3 t/s` | `5.16 GiB` | `6,507 MiB` | `55–67°C / 92.2 W` | ❌ 無快取狂讀 SSD **`50.5 GB`** |

### 2之二、轉核顯清出 `+526 MiB` 顯存後的最終重測大圖
- **階段 3 滿血重測（清顯存前後對照大圖）**：[<BENCH_DATA_DIR>\04_Phase4_ISTA_GSQ-RCO_IQ3\charts\stage3_v2_vram_boost_128k.png](results/04_Phase4_ISTA_GSQ-RCO_IQ3/charts/stage3_v2_vram_boost_128k.png)

### 3. Strata 路線最終雙軌定案（推翻原本「只留 Q3」的單一結論，升級為「日常 Q3 ＋ 純淨 Q4 雙雄並立」！）
- **日常多工主力（模式 1 候選王）→ `UD-IQ3_XXS @ 128K`（`resv 1024 / 12.0G / async`）**：`73.6 / 69.4 t/s` ＋ 穩留 `6.5–8.1 GiB` 記憶體與 `1.5 GiB` 顯存，開多網頁 100% 零卡頓、零掉速。
- **純淨推理機（模式 2 候選雙雄）**：
  - 追求 **極限流暢度與大餘量**：選 **`UD-IQ3_XXS Extreme`**（`S3R4`，**`76.9 / 71.7 t/s`**，128K 比原本 64K 還快，**0 blobs 讀檔**，仍留 `7.20 GiB` RAM！）。
  - 追求 **4-bit 滿血精度＋超快 16K+ 讀文件＋低溫靜音**：選 **`UD-IQ4_XS Extreme`**（`S3R2C`，**寫作 `68.0 t/s` 幾乎追平 Q3**、**16K 讀題 `2,159.9 t/s` 全場第一**、滿載僅 **`70°C`**，唯一前提是不開重瀏覽器分頁）。

---

## 三、配套數據圖與原始檔

- **階段 3 補測收官：128K 雙軌對決大圖（主力推薦）**：[<BENCH_DATA_DIR>\04_Phase4_ISTA_GSQ-RCO_IQ3\charts\stage3_rematch_iq3_vs_iq4_128k.png](results/04_Phase4_ISTA_GSQ-RCO_IQ3/charts/stage3_rematch_iq3_vs_iq4_128k.png)
- **早輪三量化初評對照圖**：[<BENCH_DATA_DIR>\04_Phase4_ISTA_GSQ-RCO_IQ3\charts\compare_stage2_stage3_quants_128k.png](results/04_Phase4_ISTA_GSQ-RCO_IQ3/charts/compare_stage2_stage3_quants_128k.png)
- **完整原始數據與引擎日誌**：`<BENCH_DATA_DIR>\04_Phase4_ISTA_GSQ-RCO_IQ3\raw\`（`S3A`、`S1_UD_IQ3_128K_ref`、`S3R3`、`S3R4`）與 `<BENCH_DATA_DIR>\03_Phase3_UD-IQ4_XS黃金4bit\raw\`（`S2A/B/C`、`S3R1`、`S3R2/2B/2C`）
