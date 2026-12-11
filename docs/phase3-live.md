# 第三階段：live 呼叫前準備

日期：2026-12-11。準備輪沒有設定真實金鑰、沒有呼叫 Clothsy API，也沒有消耗試穿額度。以下是實作與假的 HTTP 測試，不能當成真實試穿成功紀錄。

## 第一次真實煙霧測試（2026-12-11 06:28 UTC）

主人把 key 放進根目錄 `.env` 後跑了第一次。本節是真實呼叫紀錄；key 只檢查「有值、以 `clothsy_` 開頭」，沒有印出或記錄任何部分。

| 步驟 | 端點 | HTTP | 結果 | 延遲 |
| --- | --- | --- | --- | --- |
| 1. 確認 key（免費） | `GET /account` | 200 | `credits=100`、`scope="key"`（這把 key 有自己的配額，不和 Playground 共用） | 1.2 秒 |
| 2. 上傳人偶＋整理後衣服 | `POST /images` ×2 | 成功（client 正確解析出 image id） | 兩張都收下 | 合計 2.0 秒 |
| 3. 建立試穿 | `POST /tryons` | 422 | `PERSON_PHOTO_REJECTED`：合成人偶被拒，建立當下就同步拒絕，沒有進入輪詢 | 0.8 秒 |
| 4. 試穿後再查額度（免費） | `GET /account` | 200 | `credits=100`，**422 沒有扣額度** | 0.7 秒 |

- 試穿成功 0 次、失敗 1 次（人物照被拒）；沒有成功圖，所以沒有平均試穿延遲可記，整趟從上傳到被拒共 2.8 秒。
- 被拒的是人物照；衣服圖（`ThresholdRemover` 整理後的 JPEG）上傳成功，也沒有收到 `GARMENT_REJECTED`。但因為人物先被拒，**衣服是否會被接受仍未驗證**。
- 額度：Clothsy 帳戶 100 → 100（實際花 0 次）；本機帳本 `used=0`、`pending=0`、`refunded=1`、硬上限剩 6。
- 回應格式：上傳回應的 id 欄位與 422 錯誤碼欄位都被現有 client 正確解析，和 mock 一致，**這一輪沒有改程式**。成功／`pending` 狀態與 `resultUrl` 的真實格式因為沒走到輪詢，仍未驗證。
- 沒有換圖重試：圖庫 `frontend/public/demo/` 裡唯一的合成人物 `synthetic-mannequin.jpg` 就是腳本用的同一張（`app/demo.py` 的 `mannequin_image()`），其餘三張都是衣服，沒有「其他合成人物」可換。依照指示不自製新人物、不下載網路照片，停在這裡等主人決定人物素材。
- 報告檔：`docs/smoke-live-20261211T062815486697.json`（不含 key、上游原文或 URL）。

下一步：需要一張上游會接受的人物照（官方要求單一成人、最好全身正面）。主人決定用自己的照片或其他已授權素材後，再跑一次；本機硬上限仍有 6 次，帳戶 100 次。

## 第二次真實煙霧測試：主人人物照（2026-12-11 06:43 UTC）

主人同意用自己的照片。照片留在 repo 外的私人資料夾，只在記憶體裡經 `prepare_photo_for_upload` 轉成 JPEG（原檔 960×960 PNG、約 1.1 MB，本來就在規格內），沒有在任何地方另存副本。本文件與報告都不描述照片內容、不記錄路徑或檔名。

腳本新增三個選項（不加選項時行為和以前一樣，用合成人偶＋整理後衣服）：

```powershell
.\.venv\Scripts\python.exe -m scripts.smoke_live --person <repo 外的照片> --garment original --results-dir <repo 外的資料夾>
```

- `--person`：指定人物照。必須在 repo 外，而且必須同時給 `--results-dir`，且結果資料夾也要在 repo 外，否則在送出任何請求前就拒絕。
- `--garment original|cleaned`：送整理前的原圖（只轉正、縮放、轉 JPEG，與產品「原圖」流程相同）或整理後的白底圖。兩者冪等鍵不同，不會互相沿用。
- 報告新增「HTTP 紀錄」（每次呼叫的路徑樣板、狀態碼、回應欄位名稱、`status` 值）和「結果 URL 形狀」（只留主機與路徑樣板，token 以長度代替）。`resultUrl` 在 24 小時內免 key 可讀，等同憑證，不寫入報告。

| 步驟 | 端點 | HTTP | 回應欄位 | 結果 | 延遲 |
| --- | --- | --- | --- | --- | --- |
| 試穿前查額度（免費） | `GET /account` | 200 | `credits`、`scope` | 100 | 0.8 秒 |
| 上傳人物照＋衣服原圖 | `POST /images` ×2 | 201、201 | `expiresAt`、`id` | 兩張都收下 | 合計 1.7 秒 |
| 建立試穿（衣服原圖） | `POST /tryons` | 422 | `code`、`error` | `PERSON_PHOTO_REJECTED`，同步拒絕，未進入輪詢 | 2.0 秒 |
| 試穿後查額度（免費） | `GET /account` | 200 | `credits`、`scope` | 100，未扣額度 | 0.7 秒 |

- 結果：成功 0 次。**人物照被上游拒絕**，拒絕碼 `PERSON_PHOTO_REJECTED`。報告依設計只保存固定錯誤碼，不保存上游的 `error` 說明原文，所以沒有更細的原因。官方對人物照的要求是「一位成人、最好全身、面向鏡頭」，這次的照片是正方形 960×960，可能裁掉部分身體，但沒有證據，不下結論。
- 依指示被 422 拒絕後就停止，**沒有跑「整理後衣服」那一次**；衣服原圖和整理後的圖會不會被接受，仍未驗證（衣服兩次都在上傳階段成功，但上傳本來就不檢查內容）。
- 花費：Clothsy 帳戶 100 → 100，實際花 0 次；本機帳本 `used=0`、`pending=0`、`refunded=2`、硬上限剩 6。結果資料夾沒有產生任何檔案。
- 和 mock 的差異：上傳回應多了 `expiresAt`（client 只讀 `id`，不受影響）；422 錯誤是頂層 `code` 加字串 `error`，與既有 mock 和 `_error_fields` 的解析相符。成功回應、`pending` 狀態名稱與 `resultUrl` 的真實格式仍未實測。
- 報告檔：`docs/smoke-live-20261211T064307502086.json`。

下一步：換一張上游會接受的人物照（建議直式、全身入鏡、正面、單人）。主人換照片後，依序跑 `--garment original` 和 `--garment cleaned` 各一次即可，預計花 2 次額度。

## 第三次真實煙霧測試：Gemini Nano Banana 3 虛構人物照（2026-12-11 06:50 UTC）

改用 Gemini Nano Banana 3（`gemini-nano-banana-3`）生成的完全虛構成年人全身照，依主人更新後的要求採用自然真實場景與淺景深背景（詳細生成時間與提示詞見 [synthetic-people.md](./synthetic-people.md)）。改版後成功生成 2 張自然場景人物照（第 3 張因生圖配額上限需約 4 小時 57 分鐘重置而未再重試；先前的純色背景照已棄用未送測）。實測第 1 張（明亮客廳場景、虛構 32 歲東亞男性）即被 Clothsy 接受，接著用同一張完成整理後衣服的第二次試穿；人物照與結果圖皆保存於 repo 外私人資料夾，不納入 Git。

### 第 1 趟：人物 1 ＋ 衣服原圖（`--garment original`）

| 步驟 | 端點 | HTTP | 回應欄位 | 結果 | 延遲 |
| --- | --- | --- | --- | --- | --- |
| 試穿前查額度（免費） | `GET /account` | 200 | `credits`、`scope` | `credits=100` | 0.67 秒 |
| 上傳人物 1＋衣服原圖 | `POST /images` ×2 | 201、201 | `expiresAt`、`id` | 兩張都收下 | 合計 1.75 秒 |
| 建立試穿 | `POST /tryons` | 202 | `id`、`pollUrl`、`status` | `status="pending"`，建立成功 | 3.16 秒 |
| 輪詢試穿結果 | `GET /tryons/{id}` ×4 | 200 ×4 | `id`、`resultUrl`、`status` | 前 3 次 `pending`，第 4 次 `success` | 含等待 13.66 秒（純 HTTP 3.62 秒） |
| 下載結果圖（無憑證 GET） | `GET /i/<token 76 字元>` | 200 | `image/jpeg` | 1200×1600 JPEG（238,479 bytes），存於 repo 外 | 不計入試穿延遲 |
| 試穿後查額度（免費） | `GET /account` | 200 | `credits`、`scope` | `credits=99`（扣 1 次） | 0.69 秒 |

- 試穿總延遲（不含下載）：`18.56 秒`（`18562.0 ms`）。
- 報告檔：`docs/smoke-live-20261211T065014985890.json`。

### 第 2 趟：人物 1 ＋ 整理後衣服（`--garment cleaned`）

| 步驟 | 端點 | HTTP | 回應欄位 | 結果 | 延遲 |
| --- | --- | --- | --- | --- | --- |
| 上傳人物 1＋整理後衣服 | `POST /images` ×2 | 201、201 | `expiresAt`、`id` | 兩張都收下 | 合計 1.80 秒 |
| 建立試穿 | `POST /tryons` | 202 | `id`、`pollUrl`、`status` | `status="pending"`，建立成功 | 3.20 秒 |
| 輪詢試穿結果 | `GET /tryons/{id}` ×4 | 200 ×4 | `id`、`resultUrl`、`status` | 前 3 次 `pending`，第 4 次 `success` | 含等待 13.59 秒（純 HTTP 3.55 秒） |
| 下載結果圖（無憑證 GET） | `GET /i/<token 76 字元>` | 200 | `image/jpeg` | 1200×1600 JPEG（237,212 bytes），存於 repo 外 | 不計入試穿延遲 |
| 試穿後查額度（免費） | `GET /account` | 200 | `credits`、`scope` | `credits=98`（再扣 1 次） | 0.67 秒 |

- 試穿總延遲（不含下載）：`18.59 秒`（`18594.0 ms`）。
- 報告檔：`docs/smoke-live-20261211T065107451879.json`。

### 彙總與和 mock 的差異

- **成功率與延遲**：本次送出 2 次、成功 2 次（人物 1 搭配原圖與整理後衣服皆一次通過，平均試穿延遲 18.58 秒，不含結果下載）。人物 2 未動用額度送測。
- **額度變化**：Clothsy 帳戶 `100 → 98`（本次花費 2 次，低於本輪 4 次上限）；本機帳本 `used=2`、`pending=0`、`refunded=2`、`hard_cap=6`、`remaining=4`。
- **真實回應格式與 mock 的差異**：
  - `POST /images`（201）：真實回應欄位為 `expiresAt`、`id`（多出 `expiresAt`，client 只讀 `id`，相容）。
  - `POST /tryons`（202）：真實回應欄位為 `id`、`pollUrl`、`status`，`status` 為 `"pending"`（`MockClothsyClient` 回 `"queued"`）。`LiveClothsyClient` 已透過 `_STATUS_ALIASES` 把 `"pending"` 轉為 `"queued"`，並刻意忽略 `pollUrl`，自行組裝 `/tryons/{id}`。
  - `GET /tryons/{id}`（200）：輪詢中與成功時欄位皆為 `id`、`resultUrl`、`status`；未完成時 `status` 維持 `"pending"`（未出現 `"processing"`）且 `resultUrl` 為空值；完成時 `status` 為 `"success"`（`MockClothsyClient` 用 `"succeeded"`）。`LiveClothsyClient` 已對應 `"success" → "succeeded"` 並安全讀取 `resultUrl`。
  - `resultUrl` 形狀：兩次皆為 `https://api.clothsyai.fabricvton.com/i/<token 76 字元>`（無 query string），與 `save_result` 主機白名單與 `image/jpeg` 檢查完全吻合。
  - 衣服版本行為：`MockClothsyClient` 對 `original` 套用 75% 示範拒絕規則；真實 API 對本次合成條紋衣的原圖與整理後版本雙雙接受。
- **程式變更**：現有 `LiveClothsyClient` 與 `scripts/smoke_live.py` 均與實測格式完全相容，**未修改產品 client**；僅在 `backend/tests/test_live_client.py` 新增回歸測試 `test_live_contract_matches_observed_clothsy_responses`，鎖定實測的 `expiresAt`、`pollUrl`、`pending` 帶 `resultUrl: null` 與 `success` 回傳形狀。

## 設定與執行

根目錄 `.env` 是唯一預設設定檔；從根目錄或 `backend/` 啟動都由 `config.py` 的檔案位置定位。環境變數優先於 `.env`，可用部署環境覆寫。`.env`、根目錄 `data/` 與 `backend/data/` 都不納入 Git。不要把金鑰放在前端或命令列參數。

主人放好 `CLOTHSY_API_KEY` 後，在 **backend 目錄**執行這一個指令：

```powershell
.\.venv\Scripts\python.exe -m scripts.smoke_live
```

不必把網站切成 live，腳本會直接使用 live client；網站仍維持預設 mock。腳本先確認 key 非空且以 `clothsy_` 開頭，再確認硬上限至少剩一次，才會整理合成衣服、上傳兩張圖、建立一次非同步工作、每 2.5 秒輪詢，最多等待 180 秒。HTTP timeout 預設 75 秒且不可小於 70 秒。422 不重試；429、5xx、連線錯誤會以相同冪等鍵重試最多四次，遵守數字秒數或 HTTP 日期的 `Retry-After`。

腳本只使用 `app/demo.py` 自行繪製的 CC0 合成人偶和森林綠條紋衣服；衣服先經 `ThresholdRemover` 與既有裁切／補白／JPEG 流程。它是純色背景的合成測試素材，並非 rembg 或人物偵測的驗收。人偶可能被上游以 `PERSON_PHOTO_REJECTED` 拒絕；遇到拒絕就記錄並停止，不改用網路真人照片、不自動換圖重跑，也不承諾只放 key 就一定得到成功圖。

每次真正送出的嘗試產生 `docs/smoke-live-<UTC時間>.json`，包含上傳、建立、輪詢 HTTP、輪詢含等待、整體試穿延遲，以及本次新增已用額度和硬上限餘額。試穿總時間不含結果下載；上傳和建立含其內部重試等待。失敗報告只保留例外類別與固定允許的錯誤碼，不保存上游原文、結果 URL 或 key。沒有 key、沒有額度、衣服品質未通過時直接拒絕，不產生成功報告。

成功結果位元組保存於根目錄 `data/smoke-*.image`，不納入 Git；原始 JPEG／PNG 位元組與 AI 內容標記不重新編碼。下載獨立使用無憑證 client，僅接受官方 API HTTPS 主機、200 圖片回應、最多 15 MiB，不跟隨重新導向；若上游未來使用其他主機，腳本記錄下載未完成，須由營運者查核後再改允許名單。此時成功工作仍算已用，不能因下載失敗退款。煙霧結果是離線測試檔，不進網站快取清理排程，用完請由營運者移除。

## 本機額度帳本

預設 `LIVE_CREDIT_HARD_CAP=6`，預設帳本是根目錄 `data/live-credits.db`。可用 `LIVE_CREDIT_DB_PATH` 改位置，相對路徑仍以根目錄定位；同一帳號的網站、CLI 與程序必須共用此檔，不能換路徑或刪帳來重設額度。跨機器、其他應用或繞過本 client 的呼叫不受此本機帳本保護。

從 `backend/` 查詢，不需 key、不連線：

```powershell
.\.venv\Scripts\python.exe -m scripts.live_quota
```

輸出 `used`（已成功）、`pending`（尚未確認）、`refunded`（失敗或明確拒絕）及 `remaining`。剩餘為 `max(0, hard_cap - used - pending)`；這是**本機硬上限餘額，不是 Clothsy 帳戶餘額**，不能據此宣稱帳戶還有 100 次或 94 次。真實帳戶餘額本輪未查詢。

每個建立請求在 HTTP 前以 SQLite `BEGIN IMMEDIATE` 原子保留一筆，滿額便拒絕。單次請求內的 HTTP 重試共用冪等鍵；跨請求重送已知工作只用 GET 查詢，沒有 id 的 pending 則拒絕重新建立，避免上游冪等期限過後再扣款。產品流程與腳本共用人物／衣服／title／輸入版本 hash，避免兩種入口產生不同鍵。成功才記 `used`，`status=failed` 或建立端點明確 4xx 拒絕才釋放；逾時、斷線、5xx、無法解析回應、程序中斷都保留 `pending`。既有 mock/session 帳本維持原行為，live 硬上限另行保守攔截。

放好 key 後可只查已知工作狀態，**不建立新工作**：

```powershell
.\.venv\Scripts\python.exe -m scripts.live_quota --reconcile
```

若收到建立回應前斷線而沒有 job id，本機無法查狀態，該筆繼續占上限；應找供應商確認，不可直接當作退款。冪等鍵期限也未由本輪證實，請不要將隔日重送視為永久免費。程式中沒有可由網站使用者重設的管理端點。

## 官方文件與人物素材調查

2026-12-11 使用無憑證 HTTP 讀取官方公開文件；一般搜尋工具讀不到該網站，改由 `curl -L` 跟隨公開文件的 308 轉向。沒有送出 API request，也沒有下載任何人物圖片。

| 來源 | 查核內容 |
| --- | --- |
| [API 介紹](https://clothsyai.fabricvton.com/docs/api) | 非同步上傳、建立、2–3 秒輪詢；成功一額度，失敗退還 |
| [上傳端點](https://clothsyai.fabricvton.com/docs/api/endpoints/upload-image) | multipart `file`、JPEG／PNG、4 MB、上傳免費 |
| [建立端點](https://clothsyai.fabricvton.com/docs/api/endpoints/create-try-on) | `personImageId`、`garmentImageId`、`consent`、title、冪等鍵 |
| [查詢端點](https://clothsyai.fabricvton.com/docs/api/endpoints/get-try-on) | `pending/success/failed`、`resultUrl`、失敗回應的 `message` |
| [錯誤與限制](https://clothsyai.fabricvton.com/docs/api/errors) | 422 不原樣重送、429／5xx 退避、Retry-After、至少 70 秒 timeout |
| [快速入門](https://clothsyai.fabricvton.com/docs/api/quickstart) | 指示使用自己的 `shopper.jpg`，未附可重用且具授權的範例人物圖片 |
| [完整範例](https://clothsyai.fabricvton.com/docs/api/examples) | 以自有圖片與示意 CDN URL 示範，未找到人物素材授權 |

另嘗試公開 `/playground` 和 `/docs/api/playground`，未取得可用的範例人物頁；沒有登入私人 Playground。官網的展示圖片不代表授權可取用，也未證實是真人或合成，因此沒有採用。**本輪未找到可確認合法使用的官方人物範例**；若上游拒絕自製人偶，需主人提供已授權的合成人物素材或由官方確認範例來源與使用權，再安排下一輪；這次不使用真人照片。

## 驗證範圍

假的 HTTP 測試涵蓋：根目錄設定定位、秘密欄位 repr 遮蔽、timeout／live 輪詢設定、上傳→建立→輪詢、2.5 秒等待、429／5xx 退避與完整 Retry-After、422 不重試、跨執行緒硬上限與重啟持久化、成功計費／失敗退款、未知結果保留、單次腳本成功／拒絕／無金鑰／無額度、報告不含測試 key、原始結果保存。

本輪驗證：`pytest -q` 112 項通過（既有 Starlette/httpx 棄用警告 1 項）、`ruff check .` 通過、`mypy app scripts` 通過（25 個來源檔），前端 `npm run typecheck`、`npm run lint`、`npm run build` 均通過。本機查帳指令實跑得到 `used=0`、`pending=0`、`refunded=0`、`hard_cap=6`、`remaining=6`，沒有連外。

真實 API、真實帳戶餘額、真正成功圖及實際延遲仍待 key 放好後驗證。沒有 UI 變更，未新增本輪瀏覽器驗收；前端只重跑 typecheck、lint 與 build。本次補齊既有 live 能力，若後續發布屬修訂版；本輪未執行發布或改發布版號。
