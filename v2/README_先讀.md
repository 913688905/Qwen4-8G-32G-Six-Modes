# Qwen4Local　2026-12-19 RC2 與影片復現資料

影片 06 對應 [推理專機的條件與計時](reproduce/inference.md)。③④ 的百分比來自同版引擎比較。④ 的 320 MiB 是純文字選配。

首次使用先看 [安裝與啟動](Qwen4Local-RC2/README.md) 和 [引擎與授權](Qwen4Local-RC2/NOTICE.md)。模型、第三方引擎及角色資產需另備。軟體使用與凍結版相同的目錄及設定。

- **想對照影片**　見 [各檔成績與限制](reproduce/results.md) 、[128K 與 512K 兩批實測辨識表](reproduce/windows.md) 和 [復現操作](reproduce/README.md)。上集的 185.9 t/s 是舊④的 M03 單題。新④相同條件下該題的速度尚無保留紀錄。
- **想核對自己用的是哪個模式**　使用 Qwen4.ps1 選檔，查看回傳的 mode、key、capacity、pool_workers 和 vram_reserve_mib。templates/modes_registry.json 保留舊切換器的歷史說明和紀錄，如④峰值 189.3、⑤ 1M、⑥人類。新版公開入口由 src/policy.py 和 src/runtime_profiles.py 決定。明選⑤整合長文與人類對話，內部名稱 6_human_q4，⑥為小千。不要直接以老範本標題推定實際載入項。
- **想檢查版本**　main 已更新 Basalt 0.8.0 啟動器驗證、NOTICE、清單及重播程式。請依[四檔更新說明](../docs/REPRODUCE-RC2.md#py080)成套使用。下列雜湊只供核對歷史版本。原始 Qwen4Local-20261219-rc2.zip SHA-256 為 `dfe385b9f209a7aba3c8c4af175f172d1ddaa4f3f0281d6a58649038dee1eb00`。重新封裝的整包有自己的雜湊。校驗包含原包內清單本身及清單列出的 90 個檔案。

設備為 RTX 5060 Laptop 8 GB、i7-13700HX、32 GB RAM。實際分支會受硬體、資源餘量和輸入形式影響。這份資料沒有保證跨機速度或答對題數。拆引擎段落的實驗版未隨包提供。
