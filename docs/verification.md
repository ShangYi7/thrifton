# 本機驗證紀錄

日期：2026-12-09。工作區：`C:/Users/ast10/orca/workspaces/thrifton/weakfish`。全程 `CLOTHSY_MODE=mock`，沒有設定真實 API key、真人照片、Clothsy 請求、push 或部署。

## 自動檢查

| 指令 | 結果 |
| --- | --- |
| 後端 `python -m pytest -q` | 76 項通過；13.90 秒，有 1 則 Starlette 對 httpx TestClient 的棄用警告，沒有略過測試 |
| 後端 `python -m ruff check .` | 通過 |
| 後端 `python -m mypy app` | 通過，16 個來源檔案 |
| 前端 `npm run typecheck` | 通過 |
| 前端 `npm run lint` | 通過，0 警告 |
| 前端 `npm run build` | 通過，Next.js 16.5.1 正式建置成功 |

pytest 的去背引擎為 ThresholdRemover，pose 使用假關鍵點，live client 使用 `httpx.MockTransport`，不代表真實模型或外部 API 的準確度／可用性驗收。

## 真實本機模型

- rembg 2.0.90／u2net：用 `tests.conftest.make_garment_photo()` 產生的 1200 × 1600 合成 T-shirt 實際推論成功，得到 976 × 1264、305,724 bytes 的 JPEG，五項品質檢查通過。
- MediaPipe 0.10.35／Pose Landmarker lite：模型載入成功，在 `make_plain_photo()` 的合成雜訊圖上回傳 0 人，`ok_to_submit=false`。這只能證明負例推論能執行，沒有真人正例準確度證據。
- u2net 首次在 C 槽下載時因 `No space left on device` 失敗；改用 `U2NET_HOME=G:/temp/thrifton-weakfish-f83937dc/models` 後下載與推論成功。模型不納入 Git。

## 真實瀏覽器流程

使用 Orca 內建瀏覽器、Next.js 正式伺服器與 FastAPI，實際選檔、按下整理並檢查畫面：

- 初始空狀態：整理按鈕停用，兩張照片與品質報告保留位置。
- ThresholdRemover 單件合成衣服：973 × 1255 白底 JPEG、五項報告、100 分及下載連結可見，瀏覽器 console 沒有錯誤。
- ThresholdRemover 兩件合成衣服：80 分、單件檢查顯示「重拍」，英文建議明確寫出偵測到 2 件。
- ThresholdRemover 空背景：沒有輸出圖片，顯示找不到衣服與五項報告。後續來源把無法量測的項目改為明確的無法評估訊息，並以 pytest 驗證完整結構。
- 暫停本輪啟動的後端，按整理：顯示連線失敗提示，保留選定檔案與原圖，能重試。該步驟的代理 500 是刻意製造的錯誤情境。
- 換成真實 rembg 後端重新選取單件合成衣服：同一賣家頁顯示 976 × 1264、299 KB、100 分及下載連結，證實前後端與真實去背流程串接。
- 1440 × 900、768 × 1024、390 × 844 均截圖目視檢查。390 px 的文件寬度為 390，768 px 的可用文件寬度為 753（含捲軸佔位），均沒有水平溢出。

截圖保留於忽略目錄 `artifacts/`，不包含真人或帳號。結束工作後會停止本輪啟動的測試伺服器，依 README 可重新啟動。

## 尚未驗證與後續範圍

- 沒有真人照片、實際雜亂背景衣服或實際 Clothsy API 的端到端驗收。
- 沒有量測真實試穿延遲／成功率、使用付費額度、建立試穿成果圖庫。
- 沒有買家頁、刊登、部署、Docker 建置或投稿。
- 正式 live 啟用前需補上逾時工作對帳、共用速率限制、跨程序冪等協調，以及可驗證的 24 小時資料刪除機制；目前單程序 SQLite 的界線見 README。
- 未執行設計 skill 的獨立 inspector，畫面以 Orca 截圖和文件寬度檢查；沒有宣稱通過該 inspector。
- 本輪建立的 `.tools/` 已被 Git 忽略。清理時自動審查拒絕刪除，理由僅回覆 `blocked by policy`，因此保留原狀；C 槽空間仍偏低。

## 指引套用

使用 design-taste-frontend 的 accent-ladder：淡色工作面、單一覆盆莓色小標記、主要內容是衣服前後對照，沒有虛構業績或試穿準確度數據。

使用 modern-web-guidance 的 `html`：保留原生選檔輸入、具名區塊、`role=status`、明確「通過／留意／重拍」文字，不單靠色彩傳達結果。原始圖片放在固定比例容器，避免結果載入時擠動照片區。

使用 speak-human-tw 檢查繁中 UI 與安裝說明，沒有另外改寫既有對外稿件，也沒有發布公告。
