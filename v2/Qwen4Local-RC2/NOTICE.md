# 發行範圍與版本

本包提供本地呼叫框架、桌寵後端、設定範本與經篩選的測試紀錄。新寫的六模式框架及小千後端採 [Apache License 2.0](LICENSE)。templates/qwen4_mode_switcher.py 保留[原 MIT 聲明](LICENSE.switcher)。第三方軟體、權重及模型資產各依原作者條款使用。本包不轉授第三方內容的使用權。

## 外部資源

- Strata 的原始組合使用 0.1.77 Windows CUDA 13 引擎和完整 terminal/current，搭配驗收過的原版模型與專家資料。檔名及目錄見 [清單](assets.json)。模型安裝及轉換需另行完成。未附權重、分詞器、專家資料、CUDA DLL、引擎、Python 發行版、可選的 SM120 v5 加速讀圖器或第三方桌寵。請勿把實驗性的 PolyStrata 取代日常引擎。
- ②④使用 [Basalt 0.8.0 原始發行檔](https://github.com/jesdga95/basalt/releases/download/v0.8.0/basalt-v0.8.0-windows-x64.zip)。SHA-256 為 `2fdcc6b2a0644152b075539fbabb11671398afb20a45163283024eed8b5a26bd`。解壓後 vendor 的 basalt-v0.8.0-windows-x64 內應直接看見 bin、data、serve、uv.lock。保留該發行檔的 LICENSE 和第三方聲明。請依發行檔的安裝說明安裝獨立的 Python 環境，勿在引擎目錄新增或更改檔案。

## ②④ 的 py080 環境

**已按原說明建好 py080，卻收到 `unverified Basalt interpreter`？** 如果啟動器符合下表第一列，請保留環境，更新框架及重播檔案後再驗證。原始 RC2 附件只接受第二列。可在 [GitHub 更新指南](https://github.com/913688905/Qwen4-8G-32G-Six-Modes/blob/main/docs/REPRODUCE-RC2.md#py080) 找到要更新的四個檔案。

在 Windows x64 用 uv 0.13.9、uv 管理的 CPython 3.12.15（BUILD 20261021）及 Basalt 0.8.0 原版 `uv.lock` 驗證。下表的 SHA-256 只適用於 `py080\Scripts\python.exe`。

| 啟動器 | 位元組 | SHA-256 |
| --- | ---: | --- |
| 明選 3.12.15，標準 venv 啟動器 | 262144 | `d47cdb9156c49a956032572db1cfed8d3a68273439d8465f097289d3afef41c8` |
| 最初驗收機的 uv 啟動器 | 46592 | `97e3805ca87a66e5727163905523d45d7bd41e8d26ccd939d3c29ee92c78789e` |

原機用 `--python 3.12` 能重現第二列，但啟動器內含本機路徑，換個安裝位置就可能變動。請勿複製別人的啟動器或自行加入未知雜湊。詳見 [uv 的次版本目錄機制](https://docs.astral.sh/uv/concepts/python-versions/#minor-version-directories)。

**全新安裝** 請在 `Qwen4Local-RC2` 目錄開啟新 PowerShell 視窗，確認 uv 版本並明選 3.12.15。若已安裝多種 Python，`--managed-python` 限定使用 uv 管理的版本。指令會安裝相依套件，完成後請關閉該視窗。

```powershell
$vendor = (Resolve-Path '.\artifacts\kit_20261216\vendor').Path
$env:UV_PROJECT_ENVIRONMENT = Join-Path $vendor 'py080'
if (Test-Path -LiteralPath $env:UV_PROJECT_ENVIRONMENT) { throw 'py080 already exists' }
uv sync --project (Join-Path $vendor 'basalt-v0.8.0-windows-x64') --managed-python --python 3.12.15 --frozen --no-install-project
if ($LASTEXITCODE -ne 0) { throw "py080 setup failed" }
```

框架自身的 Python 套件依 [requirements.txt](requirements.txt) 另行安裝。未內嵌第三方 wheel。發布前請核對原始碼權屬、名稱及依賴條款，尤其不要連同自己的設定、模型、金鑰和測試工作區直接上傳。

**啟動前檢查** 完成框架的 Python 3.11 環境及 `configure.py` 後，在 `Qwen4Local-RC2` 目錄另開 PowerShell。下列指令不啟動模型。

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath '.\artifacts\kit_20261216\vendor\py080\Scripts\python.exe'
.\.venv\Scripts\python.exe -I -B -c "import sys; sys.path.insert(0, 'src'); from basalt_release import verified_registry; verified_registry(); print('Basalt registry OK')"
if ($LASTEXITCODE -ne 0) { throw "Basalt preflight failed" }
```

`Basalt registry OK` 表示原版引擎清單、263 個檔案（含 `uv.lock`）和啟動器通過檢查。這項檢查未涵蓋基底 Python 和所有已安裝套件，也不代表模型已載入。請使用可信的 uv、Python 及下載來源。
