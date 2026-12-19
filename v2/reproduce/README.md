# 如何核對六模式實驗課

[影片數據來源與限制](results.md) 列出上集、定稿範本的引擎直測、定稿設定之間的比較，以及公開入口實測。四者分列。另見 [128K 與 512K 兩批測試逐項核對](windows.md)。先對版本和輸入，再對時間。首 token 可能仍是推理內容，畫面上第一個可見字另看 visible_s。

## 離線查驗

解壓後在包含 Qwen4Local-RC2 和 reproduce 的目錄開 PowerShell。只需 Python 3.11 標準庫。以下命令不連服務也不啟動模型。

```powershell
Set-Location .\Qwen4Local-RC2
py -3.11 -I -B ..\reproduce\replay.py
py -3.11 -I -B ..\reproduce\replay.py --case M03 --mode 4
```

檢查凍結版清單及檔案、測試資料和題號，另可預覽指定題組。外部引擎、模型、後來產生的 runtime、實機速度及記憶體用量不在這個離線檢查範圍。使用原包的 configure.py 核對資產並產生設定。請使用本包新建的環境與範本，避免沿用自訂的 QW4_BASE 或另一份服務。

## 選做本機測試

在同一個 Qwen4Local-RC2 目錄，依原 README 和 NOTICE 完成依賴安裝和設定。先確定是本機空閒、沒有其他服務或桌寵正在使用。本例用④日常 128K 跑一題。會真的載入大型模型，其他案例按表替換。一次只選一組。工具只在指定 --run 後送往本機服務，無需下載測試資料。

```powershell
.\Qwen4.ps1 start
.\.venv\Scripts\python.exe -I -B ..\reproduce\replay.py --case M03 --mode 4 --reserve 1152 --run
.\Qwen4.ps1 stop
```

同一服務換案例前先用 `.\Qwen4.ps1 unload`，確認空載。需切換啟動參數時先停止自開的服務。只對自己的測試服務操作。

| 想驗證的內容 | 放在 replay.py 和 --run 之間的選項 | 看哪個結果 |
| --- | --- | --- |
| 公開入口圖文 | `--case smoke --mode 1`，可換成 2 到 5 | 128K，文字 85176 和圖片 X8-35 |
| 兩個視窗的固定短文 | `--case short --mode 4 --window 512` | 可換 1 至 5 與 128 或 512。溫度 0，視覺可用，只送文字。smoke 和⑤ hard30 也可用 --window。服務保留定稿設定，不能視為開關視覺的雙測 |
| ① 中文散文 | `--case prose --mode 1 --reserve 1792` | 只在基礎分支核對 74.1 的引擎計時，若無法配對日誌會留空 |
| ① 七項圖文 | `--case mixed --mode 1 --reserve 896` | 圖文都成功才看七次結果，直測統計見原包 results/matched.csv |
| ② 舊卷計時 | `--case hard30 --mode 2 --reserve 1664` | 逐題等權均速，另可指定 1 到 5，無自動評分 |
| ③ 長輸入 | `--case lookup --mode 3 --reserve 320` | key 這題 102,030 token，檢查 same_prompt_length、exact 及 first_s |
| ④ 一般長輸入 | `--case lookup --mode 4 --reserve 1152` | 同上 |
| ④ 專機選配 | `--case lookup --mode 4 --reserve 320` | 啟動需改用 `.\Qwen4.ps1 start --dedicated-text`，先讀 results.md 的資源條件，僅適合空閒專機 |
| ⑤ 長文再補圖 | `--case study --mode 5` | 512K，核對 120 和 X8-35、cached 及整段 staged_total_s。長文讀取可能需要數分鐘 |
| ⑥ 喚醒及追問 | `--case wake --mode 6` | 啟動用 `.\Qwen4.ps1 start --companion`，4K 兩次文字請求，沒有擷取桌面 |

指定預留值只用來檢查，不強迫改動資源設定。未填時採用 evidence.json 所列的公開入口預留，散文預設 1792。一般對話先看 /v1/plan，並在每次回覆檢查模式、內部名稱、容量、工作執行緒和預留值。study 和 wake 在回傳後檢查。若不符或在忙，該組不能拿來作同條件對照。請保留資源保護，不必故意擠占記憶體來選分支。

## 解讀數據

- questions.json 保存舊工具的散文及 30 題輸入。輸出前的 warm 不計分。M03 只檢查答案末行是否為 FINAL_ANSWER 加上原題的分隔符及 16279。hard30 只統計計時，不執行生成的程式。上集成績依保留的原始統計，缺少逐項完整跨版請求雜湊。
- wall_tps 用輸出 token 數除以 generation_s 扣除 first_s 後的秒數。client_s 另含服務來回時間。engine_decode_tps 來自引擎日誌。三者請分開比較。公開入口的取樣與輸出適配流程可能與直測不同，題目相同仍可能產生不同長度的回答。圖文七項的入口合計也和直測分開記錄。
- evidence.json 內 gateway 有 14 組歷史啟動紀錄，launch_id 用來辨識本機當時設定，跨機路徑不同會改變它。template_only 是與當時基礎範本匹配的獨立測試。missing 是片中有意保留的三處空缺。混合圖文與查找請求在 mixed.json、lookup.json，長文件與合成圖片在 sample.txt、photo.png。study 的重用量取決於引擎和輸入。
- 新增復現程式採 [Apache-2.0](../Qwen4Local-RC2/LICENSE)。沿用舊工具的測試內容保留 [MIT 授權](LICENSE.questions)。其餘依原包 [NOTICE](../Qwen4Local-RC2/NOTICE.md)。
