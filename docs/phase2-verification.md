# 第二階段本機驗證

日期：2026-12-09。分支：`ShangYi7/thrifton-hackthefashion-project-setup`。沒有切換分支、push 或部署，沒有 API key、真人素材或真實 Clothsy 請求。第一階段紀錄維持在 [verification.md](verification.md)，不把歷史結果當成本輪證據。

## 自動檢查

| 檢查 | 本輪結果 |
| --- | --- |
| `backend/.venv/Scripts/python.exe -m pytest -q`（在 backend 執行） | 98 項通過，20.78 秒；1 則既有 Starlette TestClient／httpx 棄用警告 |
| 最後補強的原圖／整理圖快取隔離測試單獨重跑 | 1 項通過，0.64 秒 |
| `python -m ruff check .` | 通過 |
| `python -m mypy app` | 通過，19 個來源檔案 |
| `npm run typecheck` | 通過 |
| `npm run lint` | 通過，0 警告 |
| `npm run build` | 通過，Next.js 正式建置含 `/`、`/sell`、`/products/[id]`、`/compare` 與圖示 |

測試新增刊登持久化、原圖／整理圖、空清單、分頁、120 字標題／Emoji、非法欄位、刊登 session 刪除權限、異站 Origin、404、人物同意、422 拒絕、限流／額度不同錯誤碼、失敗退額度、獨立比較結果、原圖較高 mock 拒絕分布、兩版相同位元組仍不共用快取，以及啟動／無請求背景清理。清理測試以短 TTL 和固定／可注入時間驗證，沒有等待真實 24 小時。

## 實際瀏覽器

使用 Next.js 正式伺服器與 FastAPI，`CLOTHSY_MODE=mock`、`GARMENT_REMOVER=threshold`、`DB_PATH=data/phase2-e2e.db`、`QUOTA_PER_SESSION=30`；只使用本輪合成衣服與人偶，沒有覆蓋既有 DB。瀏覽器驗收使用 Playwright Chromium。Ego 曾完成桌機實際刊登／試穿／比較，但 `Page.captureScreenshot` 在有上傳圖的頁面持續逾時；未將失敗截圖算成驗收證據，改用 Playwright 重新跑完整流程並成功截圖。

| 行為 | 1440 × 1000 | 390 × 844 |
| --- | --- | --- |
| 首頁瀏覽與照片切換 | 通過 | 通過 |
| 賣家選圖、整理、填標題／尺寸／價格、刊登 | 通過，forest tee／USD 23.50 | 通過，clay tee／USD 18.00 |
| 商品頁切換原始／整理照片 | 通過 | 通過 |
| 同意前人物上傳鎖住 | 通過 | 通過 |
| 同意兩項後，合成人偶品質檢查 100 分 | 通過 | 通過，亦實際選取本機檔案上傳 |
| 試穿進度與即時秒數 | 通過 | 通過 |
| 新工作成功並顯示生成／請求耗時 | 通過，約 5.0／5.1 秒 | 通過，約 5.0／5.1 秒 |
| 比較兩版獨立成功／失敗／延遲 | 通過，forest 原圖拒絕、整理成功 | 通過，clay 兩版成功；forest 原圖拒絕、整理成功 |
| 最終來源重新載入、快取標記與原始生成延遲 | 通過，5.05 秒生成 | 通過，約 0.08 秒快取請求且標示原始 5.05 秒生成 |
| 水平溢出 | 無 | 無，文件寬度不超過視窗 |

撤回同意後，人物預覽立即清除且檔案上傳重新鎖定。移除本輪自行刊登的商品，畫面顯示 **This piece has left the rack.**，再次取得該刊登為 404。

四類錯誤另以瀏覽器路由回應 fixture 驗證顯示：422 提示換清晰全身照；額度耗盡提示繼續瀏覽並找 demo 營運方；限流提示一分鐘後重試；生成失敗提示未扣額度並重試。四種情況均保留人物預覽。前端空清單與載入 503 也使用路由 fixture，分別顯示 **The rack is empty.** 和 **Collection could not load**，不混用。這些前端 fixture 不代表實際 Clothsy 回應；相應後端狀態另由 pytest 驗證。

首次瀏覽曾發現缺少圖示的 404，已補上 `app/icon.svg`；最終一般流程頁面 console 為 0 錯誤／0 警告。故意注入 422／429／502／503 的測試會產生預期的 HTTP console 錯誤。快速離開首頁時曾有 hero preload 未使用警告，不影響流程。

## 截圖

全部來自實際本機瀏覽器，沒有修改畫面內容；已目視檢查桌機／手機的選物頁、刊登頁、試穿與比較。手機比較維持兩欄並排。視窗以 `innerWidth` 驗證為 1440／390；此主機 Chromium 的全頁截圖不包含 15px 捲軸，因此 PNG 內容寬度分別是 1425／375，並非將畫面縮放後當成指定視窗。

- [桌機商品列表](screenshots/desktop-collection.png)
- [桌機刊登完成](screenshots/desktop-seller-published.png)
- [桌機試穿完成](screenshots/desktop-tryon.png)
- [桌機前後比較](screenshots/desktop-compare.png)
- [手機商品列表](screenshots/mobile-collection.png)
- [手機刊登完成](screenshots/mobile-seller-published.png)
- [手機試穿完成](screenshots/mobile-tryon.png)
- [手機前後比較](screenshots/mobile-compare.png)
- [手機空清單](screenshots/mobile-empty.png)
- [手機載入失敗](screenshots/mobile-load-failed.png)
- [手機刊登已刪除](screenshots/mobile-listing-removed.png)

## 驗證界線

- 試穿是 mock 幾何佔位圖，沒有真人虛擬試穿、AI 準確率或真實 Clothsy 額度證據。
- 第二階段的瀏覽器去背用 threshold，人物正例用精確匹配的合成人偶；不宣稱真人 MediaPipe 正例或雜亂背景 rembg 已由本輪重新驗收。
- 清理已驗證啟動與持續執行；主機關閉／休眠時不能運行排程，恢復啟動後補清理。備份、上游副本與使用者下載仍需營運方處理。
- 維持單一 uvicorn worker；匿名 session 不等於正式帳號權限。live 對帳、共用限流、跨程序協調與公開上線仍未實作。
- 本輪建立的伺服器與瀏覽器驗收工作在收尾時關閉；無部署。
