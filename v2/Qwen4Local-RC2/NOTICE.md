# 發行範圍與版本

本包提供本地呼叫框架、桌寵後端、設定範本與經篩選的測試紀錄。新寫的六模式框架及小千後端採 [Apache License 2.0](LICENSE)。templates/qwen4_mode_switcher.py 保留[原 MIT 聲明](LICENSE.switcher)。第三方軟體、權重及模型資產各依原作者條款使用。本包不轉授第三方內容的使用權。

## 外部資源

- Strata 的原始組合使用 0.1.77 Windows CUDA 13 引擎和完整 terminal/current，搭配驗收過的原版模型與專家資料。檔名及目錄見 [清單](assets.json)。模型安裝及轉換需另行完成。未附權重、分詞器、專家資料、CUDA DLL、引擎、Python 發行版、可選的 SM120 v5 加速讀圖器或第三方桌寵。請勿把實驗性的 PolyStrata 取代日常引擎。
- ②④使用 [Basalt 0.8.0 原始發行檔](https://github.com/jesdga95/basalt/releases/download/v0.8.0/basalt-v0.8.0-windows-x64.zip)。SHA-256 為 `2fdcc6b2a0644152b075539fbabb11671398afb20a45163283024eed8b5a26bd`。解壓後 vendor 的 basalt-v0.8.0-windows-x64 內應直接看見 bin、data、serve、uv.lock。保留該發行檔的 LICENSE 和第三方聲明。請依發行檔的安裝說明安裝獨立的 Python 環境，勿在引擎目錄新增或更改檔案。
- 驗收使用 uv 0.13.9、CPython 3.12.15 與發行檔內的 uv.lock。下列命令供 **全新環境** 參考。會透過 uv 安裝相依，完成後請關閉此 PowerShell 視窗。框架會核對 0.8.0.files.json 和獨立 Python 啟動器 SHA-256。版本或檔案不同時會停止。尚未驗證跨機重裝此引擎。

```powershell
$vendor = (Resolve-Path '.\artifacts\kit_20261216\vendor').Path
$env:UV_PROJECT_ENVIRONMENT = Join-Path $vendor 'py080'
if (Test-Path -LiteralPath $env:UV_PROJECT_ENVIRONMENT) { throw 'py080 already exists' }
uv sync --project (Join-Path $vendor 'basalt-v0.8.0-windows-x64') --python 3.12.15 --frozen --no-install-project
```

框架自身的 Python 套件依 [requirements.txt](requirements.txt) 另行安裝。未內嵌第三方 wheel。發布前請核對原始碼權屬、名稱及依賴條款，尤其不要連同自己的設定、模型、金鑰和測試工作區直接上傳。
