# Qwen4-35B-A3B 本機 6 大模式切換配置包 — 給未來 Agent 與開發者的調用說明

> **硬體基準**：NVIDIA RTX 5060 Laptop GPU (`8,151 MiB`, Blackwell `sm_120`, CUDA `13.0`, Driver `581.42`) ＋ Intel i7-13700HX (`8P+8E`) ＋ `31.72 GiB` DDR5-4800 ＋ YMTC 1TB NVMe (`E:\`) ＋ Windows 11 (`SeLockMemoryPrivilege` 已啟用)
> **服務端口**：統一暴露 OpenAI 相容端點於 **`http://127.0.0.1:8080/v1`**（切換模式前自動強制卸載舊引擎，**確保顯存 0 MiB 殘留**）
> **配置包位置**：`<SWITCHER_DIR>\`
> **MCP 整合位置**：`<MCP_BRIDGE_DIR>\server.py`（對應 Skill：`<SKILL_DIR>\SKILL.md`）

---

## 一、6 大定案模式（＋512K 彩蛋子檔）速查表與記憶體安全門檻

> **⚠️ 事先聲明**：不同機型、驅動、散熱與背景負載會造成實測差異；極限模式（`3_ext_strata` / `4_ext_basalt`）之 `189.3 t/s`、`169.7 t/s` 為測試峰值，請按實際需求與空閒 RAM 選用模式（`qwen4_mode_switcher.py` 啟動前會自動檢查剩餘 RAM/VRAM 並預警）。

| 模式 ID | 可用別名 | 引擎與配方 | 上下文 / KV | 實測速度 / 智商 | 啟動前建議空閒 RAM / 峰值 VRAM | 溫度 / 功耗 | 最佳使用情境 |
| :--- | :--- | :--- | :---: | :--- | :---: | :---: | :--- |
| **`1_std_strata`** *(預設)* | `1`, `daily`, `std_strata`, `prose` | **Strata `0.1.77`**<br>`GSQ-RCO-IQ3_XXS` + `1207 Q2 MTP` *(全顯卡)* | `128K` / `int8` | Code `107.7` / **Prose `92.5 t/s` (冠軍)**<br>鵜鶘 `132.4`・無損 MTP (`~86.7%`)・`0` 超時 | **`≥15G RAM`** / **`6,173 MiB`**<br>*(滿載仍留 7.7–8.0G RAM)* | `69–70°C`<br>`104–106W` | **預設日常多工**：開多網頁不卡、中文寫作潤飾、翻譯、Agent 子程序常駐懶載入 (`0 MiB` 閒置) |
| **`2_std_basalt`** | `2`, `iq`, `std_basalt`, `smart` | **Basalt `0.7.1`**<br>`NVFP4` + `MTP 106K` *(⚠️ 僅 50 系)* | `128K` / `int8 Elastic` | **30 題 `27/30 (90.0%)` 全場最高智商**<br>均 `107.5`・20K 解 `102.3`・**20K 讀 `5,294`** | **`≥20G RAM`** / `6,807 MiB`<br>*(滿載剩 3.5–3.9G RAM)* | **`68–69°C`**<br>`98.5–105.9W` | **50 系純淨高智商推理**：數學、硬核算法、程式碼審查第二意見、20K–100K 長檔高速讀題 |
| **`3_ext_strata`** | `3`, `fast`, `ext_strata`, `speed` | **Strata `0.1.77`**<br>`GSQ-RCO-IQ3_XXS` + `DFlash2 (c0.50)` *(全顯卡)* | `128K` / `int8` | **30 題均速 `134.8 t/s` 全場第 1 (`214.1s`)**<br>Code `126.8`・峰 `169.7`・**工具 `100%`・`0` 超時** | **`≥16G RAM`** / **`6,503 MiB`**<br>*(滿載仍留 7.7–8.1G RAM)* | `68–71°C`<br>`102–105W` | **零超時實戰極速**：批量程式碼／單測生成、JSON／工具調用、高併發批處理 |
| **`4_ext_basalt`** | `4`, `burst`, `ext_basalt`, `peak` | **Basalt `0.7.1`**<br>`NVFP4` + `DFlash2 (s5, resv 1152)` *(⚠️ 僅 50 系)* | `128K` / `int8 Elastic` | **單題峰 `189.3 t/s`** (`M03` 35s @ `185.9`)<br>**20K 讀 `5,948` (全場第 1)**・均 `133.6` | **`⚠️ ≥21G RAM`** / `6,895 MiB`<br>*(高壓檔！務必關重網頁防爆 RAM)* | **`68–69°C`**<br>**`95.8–98.8W`** | **單題爆發與讀題極限** *(峰值數據；`v0.7.1` 極長思考偶發 1/30 競態，請按需調用)* |
| **`5_ctx_1m`** | `5`, `1m`, `longctx`, `novel` | **Strata `0.1.77`**<br>`GSQ-RCO-IQ3_XXS` + `1207 Q2 MTP` *(全顯卡)* | **原生 `1M` (`1,048,576`)** / `q4_0` | **961K `8/8` 命中・`0%` 幻覺・`9/9` 續寫**<br>**1M 30 題 `26/30 (86.7%)`**・TTFT `2.20s`・**`0` 讀盤** | **`⚠️ ≥21G RAM`** / **`6,711 MiB`**<br>*(吃滿 961K 剩 2.96G RAM)* | **`56–62°C`**<br>**`52–64W`** | **真百萬字寫作／整庫分析**：超長小說、設定集、超大日誌。純中文創作建議加 `全程純中文輸出，嚴禁夾雜英文單詞` |
| **`5b_ctx_512k`** *(子檔)* | `5b`, `512k`, `long_fast` | **Strata `0.1.77`**<br>`GSQ-RCO-IQ3_XXS` + `1207 Q2 MTP` *(全顯卡)* | **`512K`** / `int8` | 496K `8/8` 命中・`0%` 幻覺<br>**解碼 `71.8 t/s` (1M 的 2 倍)**・PF `1,442` | **`≥19G RAM`** / `6,803 MiB`<br>*(滿載剩 3.5–4.1G RAM)* | `71–77°C`<br>`102–134W` | **128K–500K 高速寫作甜點** |
| **`6_human_q4`** *(人類專供)* | `6`, `q4`, `human`, `chat`, `iq4` | **Strata `0.1.77`**<br>`UD-IQ4_XS (4-bit)` + `1207 Q2 MTP` *(全顯卡)* | `128K` / `int8` | **Code `108.2` / 中文 `89.1 t/s`**・20K 讀 `2,289`<br>**30 題 `27/30 (90.0%)`・`0` 超時・`0` SSD 讀盤** | **`≥20G RAM`** / `6,635 MiB`<br>*(必設 `PIN=0 16.2G`；滿載剩 3.55G)* | `70°C`<br>`112W` | **人類對話／高智商 4-bit 零超時版**：全顯卡（含 30/40 系）最佳 4-bit 方案，中文寫作快過 Basalt！ |

> **未來 DLC 預留**：`7_game_coexist`（寬鬆遊戲／模擬器共存模式：`VRAM 4–6 GiB`、`RAM < 16 GiB`、`32K–64K` + `--vram-elastic`）已於 `modes_registry.json` 預留接口，後續可直接補入。

---

## 二、給 AI Agent（透過 `qwen4-local` MCP）的標準調用方式

若你是 Antigravity 或其他 MCP 客戶端，**直接呼叫 `qwen4-local` MCP 工具即可**，無需手動操作進程：

1. **查看目前啟用模式、顯存與可用模式列表**：
   - `qwen4_control(action="list_modes")` — 取得全部 5+1 模式規格與別名。
   - `qwen4_control(action="status")` — 檢查目前活動模式、引擎健康與即時 `nvidia-smi` 顯存／溫耗。
2. **手動切換模式（自動清零舊顯存再啟動新模式）**：
   - `qwen4_control(action="switch_mode", mode="2_std_basalt")`（亦支援別名 `"iq"` / `"fast"` / `"1m"` / `"daily"` / `"burst"` / `"512k"`）
   - 若要切完立刻預載進顯存：加上 `eager=True`；Strata 模式預設 `eager=False`（懶載入，閒置 0 MiB VRAM，收到第一個請求自動熱載入並在 300s 閒置後自動卸載）。
3. **自動依任務切換模式**：
   - `qwen4_control(action="switch_mode", mode="auto", task="code", context_tokens=20000)`
   - 或直接呼叫 `qwen4_chat(..., mode="auto")` / `qwen4_analyze_files(..., mode="auto")`：
     - 輸入總量 `> 480K tok` → 自動切 **`5_ctx_1m`**
     - 輸入總量 `120K–480K tok` → 自動切 **`5b_ctx_512k`**
     - 高難度推理／數學／審查 → **`2_std_basalt`**
     - 程式碼／工具／批處理極速 → **`3_ext_strata`**
     - 日常散文／翻譯／多工省顯存 → **`1_std_strata`**
4. **用完徹底釋放顯存（開遊戲／Blender／ComfyUI 前必呼叫）**：
   - `qwen4_control(action="unload")`（保留輕量懶載入守護進程、顯存歸零）
   - `qwen4_control(action="stop")`（連進程一併關閉並回傳 `nvidia-smi` 確認顯存歸零）

---

## 三、給人類／獨立腳本（CLI & PowerShell）的調用方式

### PowerShell 一鍵指令（於本資料夾執行）
```powershell
# 切換到任一冠軍模式（預設懶載入，加 -Eager 立即進顯存）
.\switch_mode.ps1 1_std_strata
.\switch_mode.ps1 2_std_basalt
.\switch_mode.ps1 3_ext_strata -Eager
.\switch_mode.ps1 4_ext_basalt
.\switch_mode.ps1 5_ctx_1m

# 自動依任務與上下文挑選模式
.\switch_mode.ps1 auto -Task longctx -ContextTokens 600000

# 徹底卸載並停止服務（驗證 0 MiB VRAM）
.\stop_all.ps1
```

### Python CLI（純標準庫，回傳乾淨 JSON）
```powershell
python "<SWITCHER_DIR>\qwen4_mode_switcher.py" list
python "<SWITCHER_DIR>\qwen4_mode_switcher.py" status
python "<SWITCHER_DIR>\qwen4_mode_switcher.py" recommend --task iq --context-tokens 30000
python "<SWITCHER_DIR>\qwen4_mode_switcher.py" switch --mode 3_ext_strata
python "<SWITCHER_DIR>\qwen4_mode_switcher.py" stop
```

---

## 四、8GB RTX 5060 實證調參鐵律（未來修改配置必讀，切勿踩坑）

1. **絕對禁止開啟 `STRATA_KV_GROW=1`**：會讓 GPU 專家槽位直接腰斬（`1,465 → 670`），速度腰斬；所有 Strata 模式一律鎖死 `STRATA_KV_GROW=0` ＋ `--kv-resident 20480`。
2. **Strata `0.1.77` 常駐 RAM 模式必開 `--adapt-async 1` 且 `--pool-workers 6`**：拿掉 `adapt-async` 散文掉 `-12.6 t/s`；i7-13700HX 僅 7 實體 P 核供專家池（1 核留主線程），`w10` 會超線程互搶。
3. **Strata `DFlash2` 必設 `--draft-conf 0.50`**：預設 `0.35` 在 8GB 筆電反而慢 `-21.5 t/s`（`105.3` vs `126.8 t/s`）。
4. **Strata 原生 `1M` 必守黃金組合**：`--kv q4_0` ＋ `--vram-reserve-mib 1856` ＋ `--prefill 1024` ＋ `--resident-budget-gib 11.5` ＋ `STRATA_RESIDENT_PIN=0`（`resv 640` 會觸發 WDDM 跌至 `8 t/s`；`resv 1600` 會把 prefill 縮成 `512` 塊慢 33%）。
5. **Basalt `0.7.1` 必鎖 `--kv int8` 與官方通用專家榜**：實驗性 `k8v4/k8v5/nvfp4` KV 在 `v0.7.1` 讀題慢 30% 且超時；`adapt 1/12/0.85 + w11 + resv 896` 為無損智商王、`adapt 64/64/0.70 + spec 5 + resv 1152` 為 DFlash2 高預留穩態配方；**啟動 Basalt 必須把 Strata CUDA 13 DLL 目錄加在 `PATH` 最前方**（切換腳本已自動處理）。
6. **請求 127.0.0.1 務必繞過系統代理**：所有腳本與 MCP 已強制 `ProxyHandler({})` / `curl --noproxy '*'`。
