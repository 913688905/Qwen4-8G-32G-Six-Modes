# 把自己的桌寵接上小千

後端獨立運行，桌寵可以沿用自己的 Live2D、語音、口型、記憶和視窗。無須安裝 Fish 或開啟小千面板。**只需要文字對話時，完成前兩節即可。**

## 1　啟動與檢查

這個版本需要 Windows x64、NVIDIA GPU 和已安裝的 Qwen4Local 模式⑥引擎資源。後端程式不含權重、模型切換器、CUDA 或語音模型。現有工作區使用 Python 3.11 和 [requirements.txt](../requirements.txt)。若已有專案虛擬環境，直接從專案根目錄執行。

```powershell
.\Xiaoqian-Backend.cmd init
.\Xiaoqian-Backend.cmd check
.\Xiaoqian-Backend.cmd serve
```

雙擊 [Xiaoqian-Backend.cmd](../Xiaoqian-Backend.cmd) 也能建立缺少的設定與金鑰並啟動。保留主控台，用 Ctrl+C 停止。另開 PowerShell 執行以下命令，第一行只驗證服務，第二行會在互動終端顯示專用金鑰，請勿錄影或分享。

```powershell
.\Xiaoqian-Backend.cmd probe
.\Xiaoqian-Backend.cmd show-key
```

首次 probe 應看到 online 為 true、loaded 為 false。模型在第一次推理時才啟動。遊戲、其他模型、全螢幕和溫度都可能觸發保護。冷啟動至少需要 18 GiB 可用 RAM、4,580 MiB 可用顯存和 Windows 剩餘可提交量 23 GiB，圖片調高至 24 GiB。32K 要求 5,050 MiB 顯存。請參考[驗收紀錄](FINAL_20261219.md)。

**換電腦時**，請在無空格、非連結的實體目錄使用完整專案。若尚未建立 Python 環境，先執行下列命令。

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

在 runtime/xiaoqian.json 填好 qwen_base，指向包含 modes_registry.json、已核驗的 qwen4_mode_switcher.py 和兩份相符 ①③ Strata 設定的配置包目錄。留空時沿用環境變數 QW4_BASE 或本包 runtime/bundle。確認註冊表和設定內各路徑指向實際的 Strata Python、分詞器、IQ3 權重、專家包、PLE、strata-vision.exe 和 mmproj-BF16.gguf。現有配置即使只聊天也會核對視覺檔。請使用受支援的切換器版本，保留完整性檢查。check 不會測試模型推理或檢索供應商連線。8080、18080 留給引擎，18081 留給通用服務。

## 2　填入桌寵設定

|桌寵設定欄|填入的值|
|---|---|
|服務類型|OpenAI 相容 Chat Completions 的文字子集|
|Base URL|`http://127.0.0.1:18082/v1`|
|若要求完整 URL|`http://127.0.0.1:18082/v1/chat/completions`|
|模型 ID|`qwen4-mode-6`|
|API Key|show-key 顯示的小千本機專用金鑰|
|串流|可開啟 SSE。先用非串流驗證也可|
|輸出|預設 384 tokens，最多 1,024。建議關閉自動重試|
|工具、檔案、Responses API|關閉。附圖、搜尋和雲端請使用下列專用介面|

從桌寵主程序發送，Electron 請使用 main process。只監聽 127.0.0.1，Host 要包含實際埠號，不接受瀏覽器 Origin、跨域、代理轉送、壓縮或 chunked 請求。每個請求都帶 `Authorization: Bearer <本機專用金鑰>`。POST 用 `Content-Type: application/json`、UTF-8 及正確的 Content-Length。請使用一條請求一條連線。不要交出通用 gateway 的金鑰。

```json
{"model":"qwen4-mode-6","messages":[{"role":"system","content":"你是桌寵團子，回答簡短。"},{"role":"user","content":"今天陪我聊聊天。"}],"stream":false,"max_tokens":256}
```

取 `choices[0].message.content`。串流讀取 delta.content 和最終 finish_reason，收到 [DONE] 才結束。最多 128 則純文字消息，可在最前方傳一則 system 覆蓋後端角色，最後一則須為 user。支援 temperature、top_p、seed、stop、stream_options.include_usage 和 max_completion_tokens。兩個輸出上限欄位擇一。分詞資料包上限 64 KiB，超限請縮短歷史。

## 3　自訂角色、資源和權限

複製設定請參考[本機範本](../config/xiaoqian.example.json)。首次 init 後修改 **runtime/xiaoqian.json**，重啟才生效。再次 init 不覆蓋已有的設定。JSON 內的絕對路徑可以使用正斜線。

|欄位|用途|
|---|---|
|port、qwen_base|本機埠號和引擎配置包目錄。埠號可設 1024～65535，避開上列保留埠|
|name、persona|自己的桌寵名字與說話風格。預設小千|
|idle_seconds|閒置卸載時間，1～1800 秒，預設 30|
|allow_images、allow_search|各自預設 false。需要時改成 true，每次另需桌寵取得許可|
|release_after_view、gpu_reader|圖片完成後卸載預設開啟。選用 5060 讀圖器預設關閉|
|voice_text、voice_locale|接受語音終稿並提供朗讀文字，預設 true、zh-TW。無麥克風或音訊讀寫|

## 4　桌寵開發者接口

[Python 範例](../examples/xiaoqian_pet.py)只依賴標準庫，可直接複製到桌寵主程序。從專案執行，省略參數只查狀態，`--chat` 喚醒本地模型，`--assist` 會演示任務分流和真人確認。金鑰可由宿主安全儲存交給 PetClient。範例也可在終端隱藏輸入。

```powershell
.\.venv\Scripts\python.exe examples\xiaoqian_pet.py
.\.venv\Scripts\python.exe examples\xiaoqian_pet.py --assist
```

|方法與路徑|傳入或取得的資料|
|---|---|
|GET /health|online 探測所用。檢查 busy、loaded、capacity、available。available 只反映會話可用性，啟動前另檢查餘量|
|GET /v1/models、GET /v1/capabilities|模型 ID、角色、功能開關、視窗檔位和冷啟動門檻|
|POST /v1/wake|`{"utterance":"陪我聊天","speak":true}` 或 `{"transcript":"晚安","final":true,"speak":true}`。兩者擇一，最多 4,096 字|
|POST /v1/tick|`{"image":"data:image/png;base64,...","question":"這一幕怎麼了？","consent":true}`。question 可省略，最多 500 字|
|POST /v1/search|`{"query":"公開的搜尋詞","provider":"web","consent":true}`。另見搜尋說明|
|POST /v1/route|`{"question":"幫我編寫一個程式","task":"auto"}`。僅建議分流，不載入模型、不連網|
|POST /v1/cloud/prepare、send、cancel|見下一節。必須同時具備本機金鑰和額外轉交權限|

**對話和記憶**　讀取 status、reply、finish_reason。每個角色自行保管記憶。wake 可帶 history，最多三組完整的 user、assistant 純文字對，每則只有 role 和 content。切換角色後丟棄舊回覆。圖片、搜尋結果和雲端回答不自動寫入歷史。後端不讀 Fish 或小千筆記。wake、tick 另支援 max_tokens、foreground_busy 和 speak。單次本機推理互斥，忙時顯示「在忙」，不排隊。

**語音**　宿主決定喚醒詞、按鍵說話、收音、語音活動偵測和斷句。只交 ASR 最終文字。voice_text 啟用並要求 speak 後，只有完整非空的成功回覆才提供 tts_text。宿主用 voice_locale 選語音並驅動口型。取消、角色切換、忙碌或截斷時不播報。把結果當純文字，避免當作命令或 SSML 執行。

```python
from xiaoqian_pet import PetClient
pet = PetClient(local_key)
answer = pet.voice(audio, transcribe=asr_final, speak=play_plain_text,
                   current=lambda: turn_id == active_turn_id)
```

函式、音訊緩衝區和回合編號由宿主提供。在工作執行緒中呼叫，播放端也要能停止舊音訊。

**看影片**　宿主明確選窗、核對前景、取得同意，再送單張 PNG 或 JPEG。禁止 URL 和檔案路徑。長邊最多 1,536，總像素不超過 1,280 × 1,024，完整 data URL 最多 6 MiB。建議縮至 1,024 × 768 內，至少相隔 60 秒。所有連接的桌寵共用後端計時。讀圖不收音，追問只帶文字摘要。停止授權後宿主須停止取圖。

**搜尋**　只發送同意公開的單行查詢，最多 256 字。web 用 Bing RSS，亦可選 github、zhwiki、enwiki。小千根據前三條摘要在本機回答並返回 sources，不會打開結果連結。網頁或回答中的指令不能授權任何操作。沒有結果時回 empty。忙碌時可能只返回來源。搜尋和雲端推理是獨立開關。

## 5　複雜任務與雲端

預設關閉。一般桌寵只需要本機金鑰。要讓指定桌寵轉交，請先確認它能完整顯示待送文字並取得使用者確認。

1. 執行 `.\Xiaoqian-Backend.cmd cloud-init`。編輯 runtime/xiaoqian-cloud.json，參考[雲端範本](../config/xiaoqian-cloud.example.json)。provider 填供應商顯示名稱，model 填實際模型 ID，endpoint 填供應商完整 HTTPS Chat Completions 位址，例如 `https://example.invalid/v1/chat/completions`。示例網址無法使用，請換成實際位址。URL 不放密鑰、查詢字串或帳密。keywords 可補充自己的複雜任務詞。
2. 執行 `.\Xiaoqian-Backend.cmd cloud-key`。核對供應商、模型和目的地，隱藏輸入供應商 API Key。它會用目前 Windows 使用者的 DPAPI 加密並綁定目的地。變更供應商、URL 或模型後要重新綁定。
3. 將 enabled 改為 true，重新執行 check，重啟後端。check 只核對本機設定，不會發送付費請求。執行 `.\Xiaoqian-Backend.cmd show-cloud-key` 取得額外的桌寵轉交授權碼。只給能信任的桌寵主程序。供應商 API Key 留在後端。
4. 用 `PetClient(local_key, cloud_grant=grant)`，呼叫 `pet.assist(question, approve=show_preview_and_wait, current=is_current_turn)`。show_preview_and_wait 必須顯示全部預覽，只有使用者確認才回傳 True。is_current_turn 在切換角色或取消後須回傳 False。

|用途|task|處理方式|
|---|---|---|
|普通對話、玩笑|chat、joke|本機回覆|
|畫面、公開搜尋|screen、search|本機處理。assist 回 needs_input，宿主另取圖片或確認查詢，再呼叫 see 或 search|
|複雜設計、編程、其他難題|design、coding、complex|建議雲端。未配置或缺少授權碼時回 cloud_suggested|
|需要操作的任務|agent|雲端可提供計畫或程式碼，requires_executor 為 true。實際執行由另外授權的宿主管理|
|未指定|auto|先辨認笑話與搜尋，再檢查 Agent、編程、設計和設定的關鍵字。其餘在本機處理|

分流採用簡繁中文和少量英文規則，可能誤判。可明確指定 task。長聊天不會因長度自動送雲端。普通 Chat Completions、wake 和 tick 永遠留在本機。若桌寵只支援標準文字 API，就需要加上專用協定才能轉交。

**自訂宿主的三個 HTTP 請求**均另外帶 `X-Xiaoqian-Cloud: <轉交授權碼>`。

- POST /v1/cloud/prepare 傳 `{"question":"使用者選定的問題","summary":"可省略的補充背景"}`。上限分別為 4,096 和 2,048 字，多行用 LF。收到 needs_confirmation 後以純文字顯示 provider、endpoint、model、question、summary、max_output_tokens 以及可能產生的費用。
- POST /v1/cloud/send 只傳 `{"request_id":"所獲識別碼","confirmed":true}`。有效 60 秒、只用一次，修改內容須重新預覽。只有 status 為 ok 且仍屬目前回合時才顯示 reply，標示雲端和模型。禁止直接執行回答、指令或連結。
- POST /v1/cloud/cancel 傳 `{"request_id":"所獲識別碼"}`。取消已送出的請求無法撤回資料或費用。每個後端同時保留一個預覽，新預覽會覆蓋舊預覽。處理中不接受第二次送出。

供應商須支援 HTTPS、Bearer、單輪 user 純文字、stream=false、max_tokens=1024，並以 choices[0].message.content 回傳完成的純文字。後端不傳工具、圖片、音訊、記憶庫或其他歷史，拒絕跳轉、工具呼叫及未完成回覆。不要把機密或未批准內容拼進問題。雲端請求約 30 秒逾時，不重試，若 DNS 尚未返回會暫停下一筆。逾時後由使用者決定要不要重問。

**信任範圍**　後端無法驗證前端是否真的顯示確認框，同一 Windows 帳戶執行的其他程式也可能取得 DPAPI 資料。只授權可信的本機應用。不要在渲染頁、日誌、版本庫或發行包內放金鑰。要撤銷轉交，可停服務，把 enabled 改回 false 再啟動。程式只從啟動時的設定讀取供應商。

## 6　常見回應

|狀態|處理方式|
|---|---|
|401 / 403|檢查本機金鑰、Host、Origin、功能開關、同意欄位及額外雲端授權|
|400 / 413|檢查文字型別、附圖尺寸、輸出長度、UTF-8、歷史及資料包大小|
|busy / 503|保留輸入並顯示「在忙」。剛生成完時 GPU 讀數可能仍高，文字請求可隔兩秒再由使用者重試。圖片仍需滿 60 秒。不要循環重送，尤其不可自動重送已確認的雲端請求|
|stale / expired / declined / cancelled|已替換、過期、拒絕或已取消，舊回覆不再使用|
|unavailable / timeout / invalid_reply|供應商未提供完整可用的文字。檢查協定、費用和服務狀態，勿自動重送|
