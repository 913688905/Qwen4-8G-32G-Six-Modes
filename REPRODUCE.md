# REPRODUCE.md — 完整復刻指南

> **這份指南僅對應 v1。** 本期影片請看 [v2 復現步驟](v2/reproduce/README.md)和[對照資料](v2/reproduce/results.md)。

> **如何一步步復現本倉庫的 6+1 大模式與全部測試數據**

---

## ⚠️ 事先聲明與復現差異預期

本文檔所有數字均來自特定測試平台的實測結果。你在自己的機器上復現時，**請以「整套 30 題均速」與「0 讀盤 / 0 超時」作為主要對照指標**，而非追求單筆峰值。以下因素會造成差異：

| 變因 | 影響範圍 |
|------|----------|
| **筆電功耗牆（TDP）與散熱設計** | 持續解碼速度、瞬時峰值瓦數、是否觸發溫度降頻 |
| **RAM 雙通道 vs 單通道、頻率差異** | Prefill 速度、PIN 頁鎖效率、換頁掉速幅度 |
| **GPU 驅動版本與 CUDA Toolkit 版本** | Basalt 模式能否啟動（需 CUDA 13）、WDDM 顯存管理行為 |
| **背景常駐程式（瀏覽器分頁、Overlay、殺毒掃描）** | 可用 RAM / VRAM，直接決定是否爆記憶體或掉速 |
| **SSD 隨機讀寫速度** | PLE / Engram 詞表直讀延遲、lazy_load 冷啟動時間 |

> **關於 `189.3 t/s`：** 此數字為模式 `4_ext_basalt` 在 HB9 M07 單題測試中的峰值，非日常均速。請以 **30 題總均速**（如 `3_ext_strata` 的 134.8 t/s）與 **0 超時 / 0 SSD 讀盤** 作為核心驗收指標。

---

## Step 1：Windows 系統與硬體前置準備

### 1.1 啟用 Large Pages（SeLockMemoryPrivilege）

Large Pages 可避免 Windows 將模型權重頁換出至 SSD，是防止「4-bit 狂讀 SSD」的關鍵。

```powershell
# 以系統管理員身分執行 PowerShell
cd bench_suite
.\enable_large_pages.ps1
```

> **注意：** 腳本會修改 Windows 安全性原則中的 `SeLockMemoryPrivilege`。**執行後必須重新登入**（或重啟）才能生效。

驗證方式：重登後，在 Strata / Basalt 啟動日誌中應看到 `Large Pages: enabled` 字樣。若未出現，請確認已正確重登且腳本以管理員權限執行。

### 1.2 筆電獨顯清顯存（核顯分流）

測試平台為 NVIDIA RTX 5060 Laptop GPU（8,151 MiB）。筆電通常同時具備 Intel 內顯（i7-13700HX 的 Iris Xe），**必須將所有桌面合成、瀏覽器渲染、Overlay 程式改指定至內顯**，讓 8GB 獨顯空載逼近 **0 MiB**。

操作步驟：

1. **Windows 圖形設定 → 顯示卡偏好：**
   - 將 `msedge.exe`、`chrome.exe`、桌面合成程式（如 Wallpaper Engine）、Discord / OBS Overlay 等設為「省電」（內顯）。
   - 僅保留 Strata / Basalt 的執行檔（或終端機）為「高效能」（獨顯）。

2. **驗證空載 VRAM：**
   ```powershell
   nvidia-smi --query-gpu=memory.used,memory.total --format=csv
   ```
   目標：`memory.used` 應接近 **0 MiB**，`memory.total` 約 **8,151 MiB**（可用 ~7,810 MiB）。

> 若獨顯空載仍佔用 500+ MiB，請逐一關閉系統匣程式、工作管理員中按 VRAM 排序排查。

### 1.3 關閉不必要背景程式 & 確認空閒 RAM 門檻

測試平台：31.72 GiB DDR5-4800，空載可用約 **23.8 GiB**。各模式啟動前建議的空閒 RAM / VRAM 如下：

| 模式 | 最低空閒 RAM | 最低空閒 VRAM | 滿載後剩餘 RAM（32G 機） |
|------|-------------|--------------|------------------------|
| `1_std_strata` | **≥ 15 GiB** | ≥ 6.6 GiB | 7.7–8.0 GiB |
| `2_std_basalt` | **≥ 20 GiB** | ≥ 7.2 GiB | 3.5–3.9 GiB |
| `3_ext_strata` | **≥ 16 GiB** | ≥ 7.0 GiB | 7.7–8.1 GiB |
| `4_ext_basalt` | **≥ 21 GiB** ⚠️ | ≥ 7.3 GiB | 3.5–4.0 GiB |
| `5_ctx_1m` | **≥ 21 GiB** ⚠️ | ≥ 7.2 GiB | ~2.96 GiB（吃滿 961K 後） |
| `5b_ctx_512k` | **≥ 19 GiB** | ≥ 7.2 GiB | 3.5–4.1 GiB |
| `6_human_q4` | **≥ 20 GiB** | ≥ 7.0 GiB | ~3.55 GiB |

> **啟動前請用工作管理員確認可用 RAM。** 若低於門檻，請關閉重網頁分頁、遊戲啟動器、模擬器等。模式切換器 `qwen4_mode_switcher.py` 內建自動空閒 RAM / VRAM 安全預警，但**手動確認仍是最佳實踐**。

---

## Step 2：引擎與模型準備清單

### 2.1 推理引擎

| 引擎 | 版本 | 適用 GPU | 備註 |
|------|------|----------|------|
| **Strata** | `0.1.77`（亦相容 `0.2.29`） | 全顯卡 RTX 30 / 40 / 50 通用 | 主流引擎，所有模式 1/3/5/5b/6 使用 |
| **Basalt** | `0.7.1` | ⚠️ **僅限 RTX 50 系列 Blackwell sm_120+** | 模式 2/4 使用；Windows 需將 Strata CUDA 13 DLL 目錄加入 PATH（見下方說明） |

> **Basalt CUDA 13 DLL 設定：** Basalt 在 Windows 上依賴 CUDA 13 Runtime。若啟動時出現 `CUDA DLL not found`，請將 Strata 安裝目錄下的 CUDA 13 DLL 資料夾路徑加入系統 `PATH` 環境變數。

### 2.2 模型權重（依 Hugging Face 倉庫名稱）

以下列出各模式所需的模型檔案。**請至對應的官方 Hugging Face 倉庫下載**，本文件不提供外部連結以避免失效。

| 來源倉庫 | 量化格式 / 檔案 | 大小 | 使用模式 |
|----------|----------------|------|---------|
| `ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF` | `IQ3_XXS` | **15.54 GB**（專家層 11.28G） | 1, 3, 5, 5b |
| `unsloth/Qwen4-35B-A3B-GGUF` | `UD-IQ4_XS` | **20.52 GB**（主檔；專家層 16.25G）＋共用 PLE / Engram 表 | 6 |
| `jesdga/Qwen4-35B-A3B-Basalt` | `Qwen4-35B-A3B-NVFP4.basalt` | **34.38 GB**（專家層 16.9G） | 2, 4 |
| 阿里 `1207` 新 MTP 草稿層 | Q2 MTP, 106K 詞表 | — | 1, 5, 5b, 6 |
| `RadixArk/Qwen4-35B-A3B-Dflash2` | DFlash2 配置 | — | 3, 4 |

> **PLE / Engram 詞表：** 存於 SSD，以硬盤直讀方式載入（0 RAM 佔用），確保 SSD 有足夠剩餘空間。

---

## Step 3：修改路徑占位符與啟動驗證

### 3.1 替換佔位符

倉庫中的 `mode_switcher/modes_registry.json` 與 `mode_switcher/profiles/*.json` 使用佔位符以保護本機路徑。請將以下佔位符替換為你的實際路徑：

| 佔位符 | 含義 | 取代為（注意 JSON 內雙反斜線 `\\`） |
|--------|------|--------|
| `<STRATA_TERMINAL_DIR>` | Strata Terminal 根目錄 | 例如 `C:\\Users\\YourName\\AppData\\Local\\Strata\\terminal\\current` |
| `<STRATA_ENGINE_CUDA13_DIR>` | Strata `0.1.77` CUDA 13 引擎與 DLL 目錄 | 例如 `C:\\Users\\YourName\\AppData\\Local\\Strata\\components\\shapes\\q4_lite\\engine\\0.1.77-windows-x86_64-cuda-cuda13` |
| `<STRATA_LOG_DIR>` | Strata 引擎日誌目錄 | 例如 `C:\\Users\\YourName\\AppData\\Local\\Strata\\launch` |
| `<MODELS_DIR>` | GGUF / Basalt 模型與 Pack 存放根目錄 | 例如 `<MODELS_DIR>` |
| `<BASALT_DIR>` | Basalt `0.7.1` 安裝根目錄（僅 50 系） | 例如 `<BASALT_DIR>` |

**操作方式：** 用文字編輯器或 PowerShell 批次取代（記得 JSON 字串中反斜線需雙寫 `\\`）：

```powershell
# PowerShell 範例（請替換為你本機實際路徑，JSON 內需用雙反斜線 \\）
Get-ChildItem -Path mode_switcher -Recurse -Filter *.json | ForEach-Object {
    $c = Get-Content $_.FullName -Raw -Encoding UTF8
    $c = $c -replace '<STRATA_TERMINAL_DIR>',      'C:\\Users\\YourName\\AppData\\Local\\Strata\\terminal\\current'
    $c = $c -replace '<STRATA_ENGINE_CUDA13_DIR>', 'C:\\Users\\YourName\\AppData\\Local\\Strata\\components\\shapes\\q4_lite\\engine\\0.1.77-windows-x86_64-cuda-cuda13'
    $c = $c -replace '<STRATA_LOG_DIR>',           'C:\\Users\\YourName\\AppData\\Local\\Strata\\launch'
    $c = $c -replace '<MODELS_DIR>',               '<MODELS_DIR>'
    $c = $c -replace '<BASALT_DIR>',               '<BASALT_DIR>'
    Set-Content $_.FullName -Value $c -NoNewline -Encoding UTF8
}
```

### 3.2 啟動驗證

**列出所有可用模式：**

```powershell
python mode_switcher/qwen4_mode_switcher.py list
```

應輸出 6+1 個模式的 ID、名稱與記憶體需求摘要。

**切換至標準模式並驗證：**

```powershell
python mode_switcher/qwen4_mode_switcher.py switch --mode 1_std_strata --eager
```

`--eager` 表示立即載入模型（非 lazy_load）。啟動後，請執行以下檢查：

```powershell
# 確認引擎健康狀態（務必加 --noproxy '*' 繞過本機代理！）
curl.exe --noproxy '*' http://127.0.0.1:8080/health

# 確認 GPU VRAM 佔用與可用量
nvidia-smi --query-gpu=memory.used,memory.total,temperature.gpu,power.draw --format=csv

# 確認系統 RAM 仍在安全範圍
systeminfo | findstr "Available Physical Memory"
```

**驗收標準：**
- `/health` 回傳正常狀態碼。
- VRAM 佔用與該模式「滿載 VRAM」數字接近（如 `1_std_strata` 約 6,173 MiB）。
- 系統 RAM 未低於該模式的最低門檻。

---

## Step 4：逐項復現四大評測題庫

> **環境依賴**：切換器（`mode_switcher/`）與 MCP（`mcp_bridge/`）為純 Python 標準庫零依賴；若要執行 `bench_suite/` 評測與生圖腳本，請先安裝：`pip install -r requirements.txt`（只需 `psutil`、`matplotlib`、`pillow`）。

所有評測腳本位於 `bench_suite/`，結果輸出至 `results/`。

### ① 標準 8 項速測 ＋ 基礎智商

```powershell
# 確保已啟動目標模式（如 1_std_strata）
python bench_suite/bench_runner.py
```

此腳本執行 8 項標準評測項目（含解碼速度、Prefill、Code、散文等）。

**對照結果檔：** `results/json/S77_1_IQ4_NewMTP_bench_results.json` 等。請比對：
- 各項目 t/s 數字與事實表中的實測值是否在同一量級（允許 ±10–20% 因硬體差異）。
- 是否出現超時或 SSD 讀盤事件（應為 **0**）。

### ② 權威 30 題高難度智商橫評

```powershell
# 第一階段：先跑單測自我驗證，確認題目與評分邏輯正確
python bench_suite/hard_bench_30.py --self-test

# 第二階段：指定引擎 URL，正式執行 30 題
python bench_suite/hard_bench_30.py --url http://127.0.0.1:8080/v1
```

**統一參數：** `temp=0.0, effort=low, max_tokens=8192`（腳本內已硬編碼，無需手動指定）。

**對照結果檔：**

| 檔案 | 內容 |
|------|------|
| `results/json/HB10_*.json` | HB10 系列 30 題結果 |
| `results/json/HB11_*.json` | HB11 系列 30 題結果（含總均速計算） |
| `results/json/HB1_*.json` | HB1 系列結果 |
| `results/json/HB13_*.json` | HB13 系列結果（1M 上下文智商測試） |

**驗收指標：**
- 各模式的 **30 題得分比**（如 Basalt NVFP4 的 27/30 = 90.0%）。
- **總均速**（如 `3_ext_strata` 的 134.8 t/s、`4_ext_basalt` 的 133.6 t/s）。
- **超時次數應為 0**（Basalt v0.7.1 偶發 1/30 超時競態，已知問題待 v0.7.2 修復）。

### ③ 原生 1M / 512K 超長上下文測試

```powershell
# 確保已啟動模式 5_ctx_1m（或 5b_ctx_512k）
python bench_suite/longctx_probe.py
```

此腳本執行：
- **8 針定位測試**（在百萬字上下文中埋入 8 個精確事實，測試模型能否準確命中）。
- **3 陷阱幻覺測試**（埋入不存在的資訊，測試模型是否會捏造）。
- **9 段小說續寫測試**（測試 TTFT 與上下文重用率）。

**對照結果檔：** `results/json/L3_GSQ_1M_q4_stage5_results.json`

**驗收指標（模式 `5_ctx_1m`）：**

| 項目 | 目標值 |
|------|--------|
| 實吃 token 數 | ~961,929 tok（108.7 萬中文字） |
| 8 針命中 | **8/8** |
| 幻覺 | **0/3** |
| 續寫 TTFT | ~2.20s（99.9% 重用率） |
| SSD 專家讀盤 | **0** |
| 解碼速度 | 34.9–37.3 t/s |
| 冷 Prefill | 577.2 t/s |

> ⚠️ **切勿調小 `--vram-reserve-mib 1856`**：1M 下稀疏索引快取佔 `1.25 GiB` VRAM，調小會讓 8GB 顯卡滿溢觸發 Windows WDDM 換頁懸崖（解碼從 `37–76 t/s` 暴跌至 `8 t/s`）。

### ④ 經典 SVG 鵜鶘 ＆ 20 時代互動《鹈鹕测试》

- **經典單圖 SVG 鵜鶘**：由 `bench_suite/bench_runner.py` 內建，對照圖見 `results/pelican/compare_6_cards_final_5champions_strip.png`。
- **20 時代互動 HTML《鹈鹕测试》**：完整提示詞已收錄於 `results/pelican/PELICAN_20_ERA_PROMPT.txt`，對應腳本為 `bench_suite/run_5champions_pelican20.py`，五強橫向截幀大圖見 `results/pelican/compare_5_champions_pelican20_showcase.png`。

---

## Step 5：常見爆記憶體 / 掉速排錯指南

| 症狀 | 根因 | 解法 |
|------|------|------|
| **4-bit (`6_human_q4`) 速度跌至 `40–60 t/s` 且 SSD 狂讀 10–50 GB** | 撞到 Windows 32G `~14.5 GiB` 頁鎖天花板，或啟動前空閒 RAM `< 20 GiB` | 1）確認 `STRATA_RESIDENT_PIN=0` 與 `--resident-budget-gib 16.2`；2）關閉多餘重網頁分頁留足 ≥ 20 GiB 空閒 RAM；3）日常多工請改用 `1_std_strata`。 |
| **原生 1M (`5_ctx_1m`) 解碼掉到 `7–9 t/s`** | VRAM 剩餘逼近 `0 MiB` 觸發 Windows WDDM 系統記憶體換頁懸崖 | 務必保持 `--vram-reserve-mib 1856` ＋ `--prefill 1024` ＋ `--kv q4_0`，並確保桌面/瀏覽器已分流至內顯。 |
| **Strata 128K 莫名腰斬至 `75 t/s` 左右** | 誤設 `STRATA_KV_GROW=1` 導致 GPU 專家槽位減半 | 一律鎖死 `STRATA_KV_GROW=0` ＋ `--kv-resident 20480` ＋ `--adapt-async 1`。 |
| **Basalt (`2/4` 號模式) 啟動即退出或報缺 DLL** | 非 RTX 50 系列顯卡（缺 `sm_120` FP4 Tensor Core），或 Windows 缺少 CUDA 13 Runtime DLL | 30/40 系請改用 Strata 模式（`1/3/5/6`）；50 系請確認 `modes_registry.json` 的 `strata_cuda13_dll_dir` 指向含 `cudart64_13*.dll` 的 Strata CUDA 13 引擎目錄。 |
| **呼叫 `127.0.0.1:8080` 報 502 / Connection Refused** | 系統 HTTP/SOCKS 代理攔截了本地迴環請求 | `curl.exe` 加 `--noproxy '*'`，Python 使用 `urllib.request.ProxyHandler({})`（本包腳本與 MCP 已內建繞過）。 |
