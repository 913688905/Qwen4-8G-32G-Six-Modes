# AGENTS.md — AI Agent / MCP 客戶端操作手冊

> **以下規則僅適用於 v1。** 操作 v2 時請依[新版入口](v2/Qwen4Local-RC2/README.md)及[新版依賴](v2/Qwen4Local-RC2/NOTICE.md)。兩版的模式編號、連接埠與啟動方式不同。

> **本檔案為機器可讀的結構化指引。**  
> 人類請改閱 [舊版說明](README-v1.md)；復刻指南見 `REPRODUCE.md`。

---

## 1. System Role & Scope

### 1.1 端點

| 項目 | 值 |
|------|-----|
| OpenAI 相容 API base URL | `http://127.0.0.1:8080/v1` |
| Chat completions | `POST /v1/chat/completions` |
| 模型名稱欄位 | 依當前已載入模式而定（見 §2） |

### 1.2 管理模式切換的唯一入口

所有引擎模式的載入、卸載、狀態查詢 **必須且只能** 透過以下兩個介面之一操作：

```
mode_switcher/qwen4_mode_switcher.py    ← CLI 主程式
mcp_bridge/server.py                    ← MCP stdio server（封裝同一套邏輯）
```

> **⛔ 禁止事項：**  
> - 不得直接呼叫 `llama-server`、手動組裝啟動參數或繞過切換器。  
> - 不得同時存在兩個引擎實例（port 衝突 + VRAM 互踩）。  
> - 不得在 `switching.lock` 持有期間發送任何載入指令。

### 1.3 目錄結構速查

```
├── README.md
├── AGENTS.md              ← 本檔案
├── REPRODUCE.md
├── LICENSE                (MIT)
├── mode_switcher/
│   ├── qwen4_mode_switcher.py
│   ├── modes_registry.json
│   ├── profiles/*.json
│   ├── switch_mode.ps1
│   └── stop_all.ps1
├── mcp_bridge/
│   ├── server.py
│   ├── SKILL.md
│   ├── start_qwen4.ps1
│   └── stop_qwen4.ps1
├── bench_suite/
│   ├── hard_bench_30.py
│   ├── bench_runner.py
│   ├── longctx_probe.py
│   ├── run_5champions_pelican20.py
│   └── enable_large_pages.ps1
└── results/
    ├── reports/
    ├── charts/
    └── pelican/
```

---

## 2. Mode Selection Decision Tree

### 2.1 模式總覽表

| # | Mode ID | 別名 / 定位 | GPU 限制 | 最低空閒 RAM | 最低空閒 VRAM | 滿載 VRAM | 典型速度 (tok/s) |
|---|---------|------------|----------|-------------|--------------|----------|-----------------|
| 1 | `1_std_strata` | 標準 Strata・日常多工・散文王 | **全顯卡** RTX 30/40/50 | ≥ 15 GiB | ≥ 6.6 GiB | 6,173 MiB | Prose 92.5 / Code 107.7 |
| 2 | `2_std_basalt` | 標準 Basalt・最高智商・讀題王 | **⚠️ 僅 RTX 50 系** (Blackwell sm_120+) | ≥ 20 GiB | ≥ 7.2 GiB | 6,807 MiB | 均速 107.5 / 30題 90.0% |
| 3 | `3_ext_strata` | 極限 Strata・零超時均速王 | **全顯卡** RTX 30/40/50 | ≥ 16 GiB | ≥ 7.0 GiB | 6,503 MiB | 30題均速 134.8 / Code 126.8 |
| 4 | `4_ext_basalt` | 極限 Basalt・單題峰值王・讀題冠軍 | **⚠️ 僅 RTX 50 系** (Blackwell sm_120+) | ≥ 21 GiB | ≥ 7.3 GiB | 6,895 MiB | 峰值 189.3 / 均速 133.6 |
| 5 | `5_ctx_1m` | 原生 1M 超長上下文・零讀盤寫作冠軍 | **全顯卡** RTX 30/40/50 | ≥ 21 GiB | ≥ 7.2 GiB | 6,711 MiB | 解碼 34.9–37.3 / 冷PF 577.2 |
| 5b | `5b_ctx_512k` | 512K int8 高速寫作甜點 | **全顯卡** RTX 30/40/50 | ≥ 19 GiB | ≥ 7.2 GiB | 6,803 MiB | 解碼 71.8 / 冷PF 1,442 |
| 6 | `6_human_q4` | 人類對話專供・4-bit 高智商零超時 | **全顯卡** RTX 30/40/50 | ≥ 20 GiB | ≥ 7.0 GiB | 6,635 MiB | Code 108.2 / Prose 89.1 / 30題 90.0% |

### 2.2 決策流程（Agent 必須遵守）

```
START
  │
  ├─ Agent 背景子任務 / 多工並行？
  │   └─ YES → 預設使用 1_std_strata（最安全、VRAM 最低 6,173 MiB、0 超時）
  │
  ├─ 零超時批處理 / 追求均速極致？
  │   └─ YES → 3_ext_strata（全顯卡通用，30題均速 134.8 t/s）
  │            ⚠️ 啟動前檢查 RAM ≥ 16 GiB、VRAM ≥ 7.0 GiB
  │
  ├─ 需要原生 1M 上下文？
  │   └─ YES → 5_ctx_1m（全顯卡通用）
  │            ⚠️ 啟動前檢查 RAM ≥ 21 GiB、VRAM ≥ 7.2 GiB
  │            ⛔ 絕不可調小 --vram-reserve-mib 1856
  │
  ├─ 需要 512K 高速長文？
  │   └─ YES → 5b_ctx_512k（全顯卡通用）
  │            ⚠️ 啟動前檢查 RAM ≥ 19 GiB、VRAM ≥ 7.2 GiB
  │
  ├─ 需要最高智商 + 人類直接對話輸出？
  │   ├─ GPU 為 RTX 50 系 (Blackwell sm_120+)？
  │   │   └─ YES → 2_std_basalt（標準）或 4_ext_basalt（極限）
  │   │            ⚠️ 啟動前檢查 RAM ≥ 20/21 GiB、VRAM ≥ 7.2/7.3 GiB
  │   └─ GPU 為 RTX 30/40 系？
  │       └─ YES → 6_human_q4（全顯卡通用，30題 90.0%）
  │                ⚠️ 啟動前檢查 RAM ≥ 20 GiB、VRAM ≥ 7.0 GiB
  │
  └─ 其他 / 不確定？
      └─ 1_std_strata（預設安全選項）
```

### 2.3 記憶體安全閘門 — Agent 必執行步驟

在呼叫 **`4_ext_basalt`、`5_ctx_1m`、`6_human_q4`、`2_std_basalt`** 之前，Agent **必須**：

1. 呼叫 `status` 指令（或 MCP `qwen4_control` action=`status`）。
2. 解析回傳中的：
   - `ram.ram_avail_gib` — 系統空閒 RAM (GiB)
   - `gpu.vram_free_mib` — GPU 空閒 VRAM (MiB)
3. **比對門檻**（見 §2.1 表格）：

| 模式 | `ram_avail_gib` 最低值 | `vram_free_mib` 最低值 |
|------|----------------------|----------------------|
| `2_std_basalt` | ≥ 20.0 | ≥ 7,200 |
| `4_ext_basalt` | ≥ 21.0 | ≥ 7,300 |
| `5_ctx_1m` | ≥ 21.0 | ≥ 7,200 |
| `6_human_q4` | ≥ 20.0 | ≥ 7,000 |

4. **若低於門檻**：
   - **回退到 `1_std_strata`**（最安全），或
   - **向使用者發出警告**，說明目前可用資源與所需差距，由使用者決定是否強制啟動。
   - ⛔ **絕不可無視閘門強行啟動導致 OOM。**

### 2.4 速度數據使用須知

- `4_ext_basalt` 的 **189.3 t/s** 為單題測試峰值，非持續均速。
- `v0.7.1` Basalt 偶發 1/30 超時競態（layer 38/39），待 v0.7.2 根治。
- **背景 Agent 子任務預設優先**：`1_std_strata`（多工安全）或 `3_ext_strata`（零超時批處理）。
- 需要給人類直接輸出高品質對話／深度審計時，再依 GPU 選擇 `6_human_q4`（全顯卡）或 `2_std_basalt`（僅 RTX 50 系）。

---

## 3. Standard CLI & MCP Invocation

### 3.1 CLI 指令（`qwen4_mode_switcher.py`）

| 指令 | 用途 | 範例 |
|------|------|------|
| `list` | 列出所有可用模式 ID 與簡述 | `python qwen4_mode_switcher.py list` |
| `status` | 顯示當前載入模式、RAM/VRAM 狀態 | `python qwen4_mode_switcher.py status` |
| `recommend` | 依系統資源與 GPU 自動推薦模式 | `python qwen4_mode_switcher.py recommend` |
| `switch --mode <id>` | 切換到指定模式（含 RAM/VRAM 安全預警） | `python qwen4_mode_switcher.py switch --mode 1_std_strata` |
| `unload` | 卸載當前模型、釋放 VRAM/RAM | `python qwen4_mode_switcher.py unload` |
| `stop` | 完全停止引擎進程 | `python qwen4_mode_switcher.py stop` |

### 3.2 MCP Server（`mcp_bridge/server.py`）— 四工具

MCP server 以 stdio transport 運行，提供以下四個 tool：

| Tool | 用途 | 關鍵參數 |
|------|------|---------|
| `qwen4_chat` | 單輪/多輪對話（OpenAI chat completions 相容） | `messages`, `model`(optional), `temperature`, `max_tokens`, `reasoning_effort` |
| `qwen4_analyze_files` | 上傳檔案並分析（支援長文讀題） | `files[]`, `prompt`, `reasoning_effort` |
| `qwen4_batch` | 批次處理多條 prompt（零超時批處理場景） | `prompts[]`, `reasoning_effort` |
| `qwen4_control` | 模式管理：`action` = `list_modes` / `status` / `switch_mode` / `unload` / `stop` | `action`, `mode`(optional), `eager`(optional) |

### 3.3 `reasoning_effort` 規則

| 請求值 | Agent 實際行為 |
|--------|---------------|
| `off` | 直接傳遞 `off`（摘要／翻譯／格式化／創意寫作預設） |
| `low` | 直接傳遞 `low`（日常推理與評測對照基準） |
| `medium` | **⚠️ 不支援** → 自動映射為 `low` |
| `high` / `xhigh` | 直接傳遞（高難度數學／演算法審查） |

### 3.4 純中文 1M 寫作的防英文提示詞

使用 `5_ctx_1m` 或 `5b_ctx_512k` 進行**純中文長篇寫作**時，建議在 `system` prompt 附加防英文夾雜指令（因 3-bit 量化於長文本高溫採樣下偶發蹦出零星英文詞）：

```text
全程純中文輸出，嚴禁夾雜任何英文單詞。
```

---

## 4. Hard Constraints & Hygiene Rules（不可違反的鐵律）

1. **代理繞過（Proxy Bypass）**：所有對 `127.0.0.1:8080` 的 HTTP 請求**必須繞過系統 HTTP/SOCKS 代理**（Python 使用 `urllib.request.build_opener(urllib.request.ProxyHandler({}))`，`curl` 使用 `--noproxy '*'`）。
2. **切換鎖與手動停止旗標協議**：
   - 切換模式期間會在 `mode_switcher/state/switching.lock` 寫入鎖檔，任何背景監護／Sidecar 均不得在此期間拉起第二實例。
   - 執行 `stop` 時會寫入 `mode_switcher/state/manual_stopped.flag`，避免背景進程擅自重啟佔用顯存。
3. **零顯存殘留衛生**：任務完成後，若使用者即將開啟遊戲、Blender、ComfyUI 或其他 GPU 負載，Agent **必須**呼叫 `unload` 或 `stop` 並讀取回傳的 `gpu.vram_used_mib` 確認顯存已歸零。
4. **不可覆蓋底層引擎鐵律**：
   - 所有 Strata 配置維持 `STRATA_KV_GROW=0`、`--kv-resident 20480`、`--adapt-async 1`、`--pool-workers 6`；
   - `3_ext_strata` 維持 `--draft-conf 0.50`；
   - `5_ctx_1m` 維持 `--kv q4_0`、`--vram-reserve-mib 1856`、`--prefill 1024`、`STRATA_RESIDENT_PIN=0`；
   - `6_human_q4` 維持 `STRATA_RESIDENT_PIN=0` 與 `--resident-budget-gib 16.2`（不可強鎖頁，否則撞 Windows 14.5G 鎖頁牆並觸發 SSD 狂讀）。
