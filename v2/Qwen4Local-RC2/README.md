# Qwen4Local · 六模式本地引擎與小千桌寵後端

Windows x64 / Python 3.11 / 驗證機 RTX 5060 Laptop 8 GB、32 GB RAM。此為原始碼候選包，依賴已安裝的引擎、分詞器及相符的模型包。可先在無模型環境驗證桌寵介面。請先閱讀 [第三方清單及授權範圍](NOTICE.md) 與 [最後一次驗收](docs/FINAL_20261219.md)。

新寫的框架與小千後端採 [Apache-2.0](LICENSE)。舊版模式切換器保留 [MIT](LICENSE.switcher)。

## 桌面陪伴

完成下方安裝後，雙擊 Xiaoqian-Pet.cmd。可使用內建名牌、自己的透明立繪或選裝 Live2D。請參閱[桌寵、換角及語音接入](docs/XIAOQIAN_SHELL.md)。本包不含角色資產及第三方執行環境。日常手動看桌面僅處理一次滑鼠所在螢幕的可見畫面。請先收好敏感視窗。遊戲自動陪看仍屬實驗，不包含在本包。

## 先跑離線測試

解壓到無空格的本機實體目錄，在此目錄開啟 PowerShell。先確認安裝 Python 3.11 x64。安裝依賴需連線或預備套件快取。測試使用回環 HTTP、模擬模型、模擬搜尋與雲端，沒有讀屏、收音或下載模型。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --only-binary=:all: -r requirements.txt
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -I -B smoke.py
```

## 接入既有資源

已有相容的切換器、註冊表和七份設定時，將本次 PowerShell 的 `QW4_BASE` 環境變數設為其完整目錄。兩個入口均可共用。只有小千會另讀 runtime/xiaoqian.json 的 qwen_base 欄位。請只使用可信任的引擎資源，外部目錄包含可執行檔。

首次安裝也可使用隨附的範本。以下提示會請你輸入本機 Strata 根目錄及資料根目錄。程式僅會在套件內新建 runtime/bundle，不複製模型或覆寫既有設定。若先前已設 QW4_BASE，該環境變數優先。指定其他 CPU、顯卡或作業系統的效能與可用性均需自行驗證。

```powershell
$strataRoot = Read-Host 'Strata 安裝根目錄'
$assetRoot = Read-Host '含 strata 與 basalt 子目錄的資料根目錄'
.\.venv\Scripts\python.exe -I -B configure.py --strata $strataRoot --assets $assetRoot
.\Xiaoqian-Backend.cmd init
.\Xiaoqian-Backend.cmd check
```

檔案需求列在 [安裝對照表](assets.json)。資料根目錄下保留 strata/models、strata/packs、basalt/models 的相對路徑，不能用任意 GGUF 改名代替。若引擎位置不同，可加 `--engine` 指向含 strata.exe 及 strata-vision.exe 的目錄。用小千時至少要準備①③的全部 Strata 資源、共用 BF16 投影器，以及 terminal/current 內的 Python 和服務。check 只檢查小千所需的主要檔案，沒有驗證所有模式或執行推理。

|公開編號|用途|依賴與視窗|
|---|---|---|
|① Strata 標準|預留桌面資源|IQ3，128K / 512K，非 50 系卡須另核相容性|
|② Basalt 標準|50 系日常使用|NVFP4，128K / 512K|
|③ Strata 極限|推理優先|IQ3，128K / 512K|
|④ Basalt 極限|50 系推理優先|NVFP4，128K / 512K|
|⑤ 人類模式|長文及圖片|IQ4_XS，128K / 512K|
|⑥ 小千|桌寵、短聊、單幀陪看|由①③派生 IQ3，4K 到 32K，圖片至少 8K|

內部舊設定名 6_human_q4 對應公開⑤。另兩個舊長文設定供特定路由使用。直接按公開編號呼叫即可。②④請按 [Basalt 依賴](NOTICE.md) 另外安裝，缺少時無法使用。請勿用清空檢查或修改指紋的方式強行啟動。

## 選一種入口

- **桌寵作者**請先讀 [小千接入方法](docs/XIAOQIAN_BACKEND.md)。使用 `.\Xiaoqian-Backend.cmd serve` 後，另開終端執行 `.\Xiaoqian-Backend.cmd probe`。範例 [PetClient](examples/xiaoqian_pet.py) 僅需 Python 標準庫。小千不綁定特定前端。沒有附角色、記憶庫或語音供應商。
- **一般使用者**可用以下本機服務。引擎採獨占方式使用。先關閉自己開啟的另一個後端，再使用此入口。請先查看腳本，遵循本機 PowerShell 執行政策。

```powershell
.\Qwen4.ps1 start
.\Qwen4.ps1 status
.\Qwen4.ps1 models
.\Qwen4.ps1 plan '用一句話打招呼' --mode 6
.\Qwen4.ps1 chat '用一句話打招呼' --mode 6
.\Qwen4.ps1 unload
.\Qwen4.ps1 stop
```

通用介面預設僅本機。需要時在啟動命令明確增加 `--office` 或 `--network`，例如從 office/inbox 讀指定檔，或使用 search 向外部檢索服務送出公開查詢。代理功能預設關閉。用 `.\Qwen4.ps1 --help` 檢查可用的子命令。請勿發布 runtime、office、環境變數、鑰匙、實際畫面或使用紀錄。

## 如何讀成績

[Basalt 0.9.0 模式④補測](docs/BASALT090_20261219.md)另有 34,887 token 單次長文驗證。發行候選仍固定 0.8.0。

[兩輪舊版對照](results/comparison.md)、[分模式紀錄](results/turns.csv)、[資源與啟動](results/runs.csv)、[調整配對](results/matched.csv)、[③④完整舊題](results/extreme.csv)、[最後篩選](results/pilot.csv)、[小千](results/companion.json)。每一批的配置與採樣日期不同。最後的 128K 指上下文上限，最長實際輸入 16,552 token。通過離線測試不等於完成跨硬體驗收。
