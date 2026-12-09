# Qwen4-35B-A3B 本地部署終極優化總結報告（五大第一定案版）

> **測試日期**：2026-12-06 ～ 2026-12-08
> **硬體環境**：NVIDIA RTX 5060 Laptop GPU (`8,151 MiB` Blackwell `sm_120`, Driver `581.42` / CUDA `13.0`, 空載顯存優化至 `0 MiB` / 可用 `7,810 MiB`) ＋ Intel Core i7-13700HX (`8P+8E`, AVX-2) ＋ `31.72 GiB` DDR5-4800 ＋ YMTC 1TB NVMe (`E:\`) ＋ Windows 11 家庭中文版（`SeLockMemoryPrivilege` Large Pages 已啟用）
> **視覺總覽大圖**：[final_5_champions_grand_dashboard.png](results/08_總結報告與模式切換配置包/final_5_champions_grand_dashboard.png)（`<SWITCHER_DIR>\final_5_champions_grand_dashboard.png`）
> **新增 6 號人類專供 Q4 檔**：回應社群對 4-bit 對話品質與 30/40 系相容需求，新增 **`6_human_q4`**（`Strata 0.1.77` + `UD-IQ4_XS` + `1207 Q2 MTP`，`PIN=0 16.2G`，全顯卡通用、Code `108.2` / 中文 `89.1 t/s`、30 題 `90.0%`、0 超時、0 讀盤）。
> **未來 DLC 註記**：原「階段 6：遊戲／模擬器共存寬鬆模式（`VRAM 4–6 GiB / RAM < 16 GiB / 32K–64K`）」編號調整為 `7_game_coexist` 保留為未來 DLC。

---

## 一、核心躍遷：從「64K 69.9 t/s 現役基線」到「128K 189.3 t/s ＋ 原生 1M 百萬字」

| 維度 | 階段 0.5 現役基線 (`v0`) | 最終五大第一最佳實測 | 提升幅度 |
| :--- | :---: | :---: | :---: |
| **短／中程解碼均速** | `69.9 t/s` (`64K`) | **`134.8 t/s`** (`HB11` 30題總均速, `128K`, `0`超時) | **`1.93×` (`+92.8%`)** |
| **單題持續爆發峰值** | `78.8 t/s` (`64K`) | **`189.3 t/s`** (`HB9` `M07`；`M03` 6,442 tok 連跑 35s 均 **`185.9 t/s`**) | **`2.40×` (`+140.2%`)** |
| **中文散文解碼速度** | `62.7 t/s` (`64K`) | **`92.5 t/s`** (`S77_C`, `128K`, 僅佔 `6,173 MiB` VRAM!) | **`1.48×` (`+47.5%`)** |
| **20K 長文讀題 (Prefill)** | `1,773 t/s` (`16K`) | **`5,948 t/s`** (`HB9`) / **`5,294 t/s`** (`HB10`) | **`3.35×` (`+235.5%`)** |
| **30 題高難度智商評測** | — (舊 4 題思考截斷) | **`27 / 30 (90.0%)`** (`HB10` 數學滿分 8/8、0 超時) | **純淨不降智天花板** |
| **可用原生上下文極限** | `64K` | **原生 `1M (1,048,576)`**（實吃 `961,929 tok` / `108.7 萬字`, **`8/8` 命中、`0%` 幻覺、`0` SSD 讀盤、`HB13 86.7%`!**） | **`16×` 上下文且零降智** |
| **空載與桌面共存衛生** | 核顯未分離 (`943 MiB` 佔用) | **空載 `0 MiB` VRAM** ＋ 一鍵切換強制清零 ＋ `300s` 懶卸載 | **零顯存殘留** |

---

## 二、五大第一最終定案規格表

| 席次 | 模式 ID | 引擎與黃金配方 | 上下文 / KV | 核心速度 & 智商 | 顯存 / RAM 餘量 / 讀盤 | 溫度 / 功耗 |
| :---: | :--- | :--- | :---: | :--- | :---: | :---: |
| **①** | **`1_std_strata`**<br>*(標準・Strata 第一)* | **Strata `0.1.77`** + `GSQ-RCO-IQ3_XXS` + 阿里 `1207` 新 Q2 MTP<br>`Pinned 11.5G`, `resv 896`, `w6`, `--adapt-async 1` | `128K` / `int8` | Code `107.7` / **Prose `92.5 t/s`（冠軍）**<br>無損 MTP (`~86.7%`)・`0` 超時・SVG 鵜鶘 `132.4` | **`6,173 MiB`**（剩近 `2.0G`）<br>剩 **`7.7–8.0G` RAM**・`0` 讀盤 | `69–70°C`<br>`104–106W` |
| **②** | **`2_std_basalt`**<br>*(標準・Basalt 第一)* | **Basalt `0.7.1`** + `NVFP4` + `MTP 106K`<br>`resv 896`, `adapt 1/12/0.85`, `w11` | `128K` / `int8 Elastic` | **30 題 `27/30 (90.0%)` 全場最高智商**<br>均 `107.5`・20K 解 `102.3`・20K 讀 `5,294`・SVG 鵜鶘 `110.1` | `6,807 MiB`（剩 `1.34G`）<br>剩 `3.5–3.9G` RAM・`0` 讀盤 | **`68–69°C`**<br>`98.5–105.9W` |
| **③** | **`3_ext_strata`**<br>*(極限・Strata 第一)* | **Strata `0.1.77`** + `GSQ-RCO-IQ3_XXS` + 官方 `DFlash2`<br>`conf 0.50`, `spec 6`, `Pinned 11.5G`, `resv 448`, `w6`, `async 1` | `128K` / `int8` | **30 題總均速 `134.8 t/s` 全場第 1 (`214.1s`)**<br>Code `126.8`・峰 `169.7`・工具 `100%`・`0` 超時・SVG 鵜鶘 **`143.5`** | **`6,503 MiB`**（剩 `1.65G`）<br>剩 **`7.7–8.1G` RAM**・`0` 讀盤 | `68–71°C`<br>`102–105W` |
| **④** | **`4_ext_basalt`**<br>*(極限・Basalt 第一)* | **Basalt `0.7.1`** + `NVFP4` + `DFlash2`<br>`spec 5`, `resv 1152`, `adapt 64/64/0.70`, `w11` | `128K` / `int8 Elastic` | **單題峰 `189.3 t/s`** (`M03` 35s @ `185.9`)<br>**20K 讀 `5,948`（冠軍）**・均 `133.6`・SVG 鵜鶘 `138.6` | `6,895 MiB`（剩 `1.25G`）<br>剩 `3.5–4.0G` RAM・`0` 讀盤 | **`68–69°C`**<br>**`95.8–98.8W`** |
| **⑤** | **`5_ctx_1m`**<br>*(超長上下文第一)* | **Strata `0.1.77`** + `GSQ-RCO-IQ3_XXS` + 阿里 `1207` 新 Q2 MTP<br>`resv 1856`, `pf 1024`, `res 11.5G`, `PIN=0`, `w6`, `async 1` | **原生 `1M`** / `q4_0` | **961K `8/8` 命中・`0%` 幻覺・`9/9` 續寫 (TTFT `2.20s`)**<br>**1M 30 題 `26/30 (86.7%)`** (`53.4 t/s`)・SVG 鵜鶘 `55.3` | **`6,711 MiB`**（剩 `1.10G`）<br>剩 `2.96G` RAM・**`0` SSD 讀盤** | **`56–62°C`**<br>**`52–64W`** |
| **⑥** | **`6_human_q4`**<br>*(人類對話專供 4-bit・全顯卡通用)* | **Strata `0.1.77`** + `UD-IQ4_XS` (4-bit) + 阿里 `1207` 新 Q2 MTP<br>`PIN=0`, `res 16.2G`, `resv 448`, `w6`, `--adapt-async 1` | `128K` / `int8` | **Code `108.2` / 中文 `89.1 t/s`**・Q1 `117.4`・20K 讀 `2,289`<br>**30 題 `27/30 (90.0%)` (嚴格 `89.7%`)・`0` 超時・`0` 讀盤** | `6,635 MiB`（剩 `1.18G`）<br>剩 `3.55G` RAM（建議啟動前空閒 `≥20G`） | `70°C`<br>`112W` |

> **附贈彩蛋子檔 `5b_ctx_512k`**（`Strata 0.1.77` `GSQ-RCO + 1207 MTP + 512K int8`）：496K 實吃 `8/8` 命中、`0%` 幻覺、解碼 **`71.8 t/s`**（1M 的 2 倍）、冷讀 `1,442 t/s`、暖續寫 TTFT `1.86s`。

---

## 三、所有成果檔案與影片素材索引

- **總進度表**：[00_總進度打鉤表與最終模式總覽.md](results/00_總進度打鉤表與最終模式總覽.md)（`<BENCH_DATA_DIR>\00_總進度打鉤表與最終模式總覽.md`）
- **經典 6 圖 SVG 鵜鶘橫向大對比**：[compare_6_cards_final_5champions_strip.png](results/07_鵜鶘測試合集_影片對比專用/compare_6_cards_final_5champions_strip.png)（`<BENCH_DATA_DIR>\07_鵜鶘測試合集_影片對比專用\compare_6_cards_final_5champions_strip.png`）
- **五大第一《鹈鹕测试》20 時代互動 HTML 合集與評比截幀大圖**：
  - 資料夾：`<BENCH_DATA_DIR>\07_鵜鶘測試合集_影片對比專用\20時代互動鵜鶘測試_5冠王\`
  - 總覽截幀大圖：[compare_5_champions_pelican20_showcase.png](results/07_鵜鶘測試合集_影片對比專用/20時代互動鵜鶘測試_5冠王/compare_5_champions_pelican20_showcase.png)
- **5 模式一鍵切換配置包與未來 Agent 說明**：
  - 切換器：[qwen4_mode_switcher.py](results/08_總結報告與模式切換配置包/qwen4_mode_switcher.py) / [switch_mode.ps1](results/08_總結報告與模式切換配置包/switch_mode.ps1) / [stop_all.ps1](results/08_總結報告與模式切換配置包/stop_all.ps1)
  - 未來 Agent 調用指南：[README_給未來Agent與開發者的調用說明.md](results/08_總結報告與模式切換配置包/README_給未來Agent與開發者的調用說明.md)
  - MCP v2.0 整合：[server.py](mcp_bridge/server.py) ＋ Skill [SKILL.md](mcp_bridge/SKILL.md)
- **各階段詳測報告與高清圖表**：
  - 階段 0.5 基線：`<BENCH_DATA_DIR>\00_Phase0_現役基線對照\`
  - 階段 1 免費調優：`<BENCH_DATA_DIR>\01_Phase1_Strata升級與免費調優\`
  - 階段 2–3 量化橫評：`<BENCH_DATA_DIR>\03_Phase3_UD-IQ4_XS黃金4bit\`、`<BENCH_DATA_DIR>\04_Phase4_ISTA_GSQ-RCO_IQ3\`
  - 階段 4–4d Basalt NVFP4：`<BENCH_DATA_DIR>\05_Phase5_Basalt071_NVFP4\`、`05b`、`05c`、`05d`
  - 階段 4e Strata 0.2.29 反擊戰：`<BENCH_DATA_DIR>\05e_Strata0229反擊戰_1207新MTP與DFlash2與GSQ\`
  - 階段 5 原生 1M 四強淘汰賽：`<BENCH_DATA_DIR>\02_Phase2_長上下文128K與512K\`
