# ThriftOn

> ThriftOn is a pre-flight check and listing assistant for secondhand sellers: it catches photos that will produce a bad try-on before a credit is spent, sends the photos that pass to Clothsy as they are, and turns them into consistent catalog photos for the listing.

- **Pre-Recorded Static Showcase (Hugging Face Space)**: <https://huggingface.co/spaces/ShangYi7/thrifton>（直連：<https://shangyi7-thrifton.static.hf.space>）
- **GitHub Repository**: <https://github.com/ShangYi7/thrifton>

HackTheFashion Global'26 原型。2026-12-11 的 A/B 實驗顯示「先整理再試穿更準」站不住（整理後 2 勝 9 平 4 敗），所以轉向：賣家上傳後先跑**試穿前把關**，會失敗的照片在花額度前就建議重拍；通過的照片才能刊登。**試穿送的是賣家原圖**（只做縮放、轉正、轉 JPEG），因為 A/B 和重測都顯示 Clothsy 吃原圖比較準；固定 1200×1600 白底置中的上架照只用在商品列表和商品頁，不宣稱能讓試穿更準。`/compare` 改為離線重播已記錄結果的唯讀展示，不呼叫試穿、不花額度。轉向的實測結果見 [docs/pivot-results.md](docs/pivot-results.md)。試穿服務預設為 **mock**，不需要 API key，不消耗 Clothsy 額度；成功圖是合成佔位圖，不是真實虛擬試穿。

## Run Live Locally

To run the full interactive FastAPI + Next.js app locally with your own Clothsy API key (not included in this repository):

1. **Clone the repository**

   ```bash
   git clone https://github.com/ShangYi7/thrifton.git
   cd thrifton
   ```

2. **Create `.env` from `.env.example` and add your own Clothsy API key**

   ```bash
   cp .env.example .env
   ```

   Edit `.env` (gitignored, never commit it):

   ```dotenv
   CLOTHSY_MODE=live
   CLOTHSY_API_KEY=<your-own-clothsy-api-key>
   QUOTA_TOTAL=30
   QUOTA_PER_SESSION=3
   LIVE_CREDIT_HARD_CAP=30
   AUTO_SEED_DEMO=true
   ```

3. **Option A — Run in a single Docker container (recommended, models pre-downloaded at build)**

   ```bash
   docker build -t thrifton .
   docker run --rm -p 7860:7860 --env-file .env thrifton
   ```

   Open <http://127.0.0.1:7860>.

4. **Option B — Run backend and frontend directly**

   Follow the Python + Next.js commands in [安裝與啟動](#安裝與啟動) below, keeping `CLOTHSY_MODE=live` and `CLOTHSY_API_KEY` in root `.env`.

## 安裝與啟動

使用 Python 3.11／3.12、Node.js 20.9 以上與 npm，建議預留至少 3 GB 給套件、模型與建置產物。Windows 從此工作區執行 PowerShell：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
Copy-Item ../.env.example ../.env
.\.venv\Scripts\python.exe scripts/download_models.py
$env:CLOTHSY_MODE = 'mock'
$env:GARMENT_REMOVER = 'u2net'
# 選填：空間不足時將模型放到其他目錄（也可寫在根目錄 .env）。
# $env:REMBG_HOME = '<path-to-models>'
.\.venv\Scripts\python.exe -m uvicorn app.main:app_factory --factory --host 127.0.0.1 --port 8000
```

鎖檔包含測試工具，固定這次 Windows／Python 3.12 驗證的版本；原始依賴為 `requirements.txt`、`requirements-dev.txt`。Linux/macOS 將 `.venv\Scripts\python.exe` 換成 `.venv/bin/python`，若鎖檔有平台差異，改安裝 `requirements-dev.txt`。MediaPipe 固定在含 Pose Landmarker 的 0.10.35。

MediaPipe 模型約 6 MB；rembg 首次整理會下載 `u2net` 模型（約 176 MB）到 `REMBG_HOME/models/<模型名>/`，之後使用本機快取。模型下載需網路，推論本身不花額度；每張照片在 CPU 上約 5 秒。若暫時不下載模型，可以先用 `$env:GARMENT_REMOVER = 'threshold'` 啟動；這個替代引擎僅適用有對比的單色背景，沒有模型信心值，所以**不做輪廓信心檢查**（衣架與道具檢查照跑），不能代表雜亂背景已驗收。

`GARMENT_REMOVER` 兩種值：`u2net`（預設）與 `threshold`。舊設定值 `rembg` 視為 `u2net`；`cloth_seg` 因權重沒有標授權已移除，設定成它會拒絕啟動。模型選擇與授權見 [docs/licenses.md](docs/licenses.md)。

第二個終端機啟動前端：

```powershell
cd frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

開啟 <http://127.0.0.1:3000>。前端以同源 `/api/*` 代理到後端，`BACKEND_URL` 只由 Next.js 伺服器讀取；前端沒有 Clothsy key。正式建置可用 `npm run build`、`npm run start`。

## 第二階段示範

在 `backend/` 明確執行以下指令建立三件合成衣服刊登；應用啟動不會自動填入資料，空資料庫會顯示獨立空狀態。重跑會依標題略過已存在的三件示範商品，不覆蓋其他刊登：

```powershell
$env:CLOTHSY_MODE = 'mock'
.\.venv\Scripts\python.exe -m scripts.seed_demo
```

1. `/sell` 選取 `frontend/public/demo/forest-original.jpg`，按 **Run the check**；通過把關後填標題、尺寸、美元價格並按 **Publish listing**。
2. `/` 的商品卡與 `/products/[id]` 均可切換 **Original / Cleaned** 檢視，刊登與兩版衣服圖存進 `DB_PATH` 的 SQLite。原圖會移除 EXIF、校正方向並轉為符合上傳限制的 JPEG，保留原背景；不保留含位置資訊的檔案原始位元組。
3. 商品頁按 **Try it on me**，勾選圖片處理同意與成年確認，再上傳人物照，或按 **Use synthetic mannequin**。先顯示品質報告，再送試穿；衣服一律送賣家原圖，買家不用選版本。進度為等待狀態及真實經過秒數，不捏造完成百分比。
4. `/compare` 是離線唯讀展示：營運方先在 `backend/` 執行 `.\.venv\Scripts\python.exe -m scripts.build_showcase --root <A/B 圖片目錄> --out <repo 外的展示目錄>`，再在 `.env` 設 `SHOWCASE_DIR=<展示目錄>`。頁面分「Stopped／Cleared」兩組，顯示原圖、上架照、已記錄的試穿圖、把關原因、A/B 分數與重測結果；不建立試穿、不花額度。未設定時顯示未設定狀態。舊的兩版比較端點 `POST /compare/{id}` 已移除。

mock 不再對原圖加額外拒絕規則（舊版的 75% 規則會讓示範看起來像整理圖比較好，和真實測試結果相反）。本輪沒有啟用 live。

人物品質仍使用 MediaPipe；只有完全符合程式產生圖像內容的合成人偶，在 mock 模式使用固定 pose 以便不使用真人完成示範。其他照片不會繞過模型。缺少 pose 模型會顯示服務不可用，不能靜默放行。後端在品質檢查與試穿端點都驗證兩項同意。

刊登刪除僅允許原刊登 session，cookie 遺失將無法管理舊刊登。這是本機匿名 session 原型，沒有帳號登入或付款能力，不適合公開營運。

### Demo 圖片來源與授權

- `frontend/public/demo/` 的三張衣服照片與 `synthetic-mannequin.jpg` 全由 [app/demo.py](backend/app/demo.py) 使用 Pillow／固定種子的 NumPy 紋理自行繪製，透過 [seed_demo.py](backend/scripts/seed_demo.py) 輸出，沒有真人、網路抓圖、品牌素材或第三方照片。這些合成示範圖片以 [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/) 提供，無須標示攝影者；合成人偶只供選填 mock 流程，商品種子圖庫中只有衣服。
- 截圖（`docs/screenshots/pivot-*.png`）與離線展示（`/compare`、額度用完時的範例展示）使用的衣服原圖來源皆為 [Pexels License](https://www.pexels.com/license/)（允許修改後使用），完整攝影師署名與原圖連結見 [docs/ab-sources.md](docs/ab-sources.md)。
- 截圖與離線展示中的試穿結果人物均為 AI 生成的完全虛構成年人（詳見 [docs/synthetic-people.md](docs/synthetic-people.md)），並由 Clothsy 生成試穿效果，不含任何真人或作者照片。

## Docker 與 Hugging Face Spaces 部署

- **目前公開部署（免費靜態展示 Space）**：因 Hugging Face 免費帳號僅提供 Static Space（Docker/Gradio `cpu-basic` 需 PRO 訂閱），線上公開展示部署於免費 Static Space <https://huggingface.co/spaces/ShangYi7/thrifton>（直連 <https://shangyi7-thrifton.static.hf.space>），以 `backend/scripts/build_static_space.py` 從離線展示資料建置 6 組精選範例（3 組被把關擋下、3 組通過＋原圖試穿成功，全部標明 Pexels 來源與 AI 虛構人物），不需 key、不呼叫 live API。
- **完整動態版單容器 `Dockerfile`**：根目錄亦提供多階段建置 `Dockerfile`（適用本機 Docker 或支援 2 GB+ RAM 的 Docker 託管平台／HF PRO Docker Space）：

- **單容器架構**：Next.js standalone 前端監聽 `0.0.0.0:7860`（Hugging Face Spaces 預設埠），透過同源 `/api/*` 反向代理至同一容器內的 FastAPI 後端（`127.0.0.1:8000`，單一 uvicorn worker）。
- **預先下載模型**：MediaPipe Pose Landmarker（~6 MB）與 `rembg u2net`（~176 MB，Apache-2.0）皆於 `docker build` 階段下載進映像（`REMBG_HOME=/app/models`），容器啟動不需再聯網抓模型。
- **Hugging Face Space 環境設定**：
  - **Secret**（僅在 Space Settings → Variables and secrets 新增，絕不寫入 repo）：`CLOTHSY_API_KEY`
  - **Variables**：`CLOTHSY_MODE=live`、`QUOTA_TOTAL=30`、`QUOTA_PER_SESSION=3`、`LIVE_CREDIT_HARD_CAP=30`、`AUTO_SEED_DEMO=true`
  - 容器啟動腳本 `docker/start.sh` 會自動讀取 HF 注入的 `SPACE_HOST`，將 `https://$SPACE_HOST` 加入允許 Origin，並設定 `SESSION_COOKIE_SECURE=true`、`SESSION_COOKIE_SAMESITE=none`，確保在 `huggingface.co/spaces/...` iframe 內也能維持 session cookie。
- **暫時性儲存（Ephemeral Storage）與 24 小時清理**：
  - 免費 CPU Space 重啟或休眠喚醒時，`/tmp/thrifton-data` 中的 SQLite 資料庫（刊登、上傳圖、試穿快取與額度計數）會清空重建。
  - 啟動時會自動重新初始化資料庫，並在資料庫為空時自動播種三件 CC0 合成示範商品，同時啟動每 60 秒一次的背景清理排程，確保試穿結果在 24 小時內清除（`secure_delete=ON` + WAL truncate）。
  - 試穿額度（全站或單一 session）用完時，商品頁試穿區塊會自動切換顯示離線範例展示（把關攔下 vs 通過＋原圖試穿成功案例），賣家頁的免費試穿前把關與上架照整理仍可正常運作。
  - 注意：因免費 Space 採暫時性儲存，容器重啟後本機 SQLite 額度計數會歸零，若需長期跨重啟追蹤實際帳戶額度，請以 Clothsy 帳戶餘額為準或開啟持久化儲存。

本機以 Docker 建置與 mock 模式試跑：

```bash
docker build -t thrifton .
docker run --rm -p 7860:7860 -e CLOTHSY_MODE=mock thrifton
```

開啟 <http://127.0.0.1:7860>。

## 合成示範圖片

本輪不使用任何真人照片。以下指令產生單件衣服、多件衣服與空背景三種合成 JPEG，放在不納入 Git 的 `artifacts/`：

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.make_demo
```

在 `/sell` 選擇 `artifacts/synthetic-shirt.jpg`，按 **Run the check**，先看把關結果（Cleared for try-on／Retake recommended 與原因），再看上架照與每一項檢查。多件衣服與空背景會顯示重拍提示；失敗時保留已選照片，可以直接重試。

## API 與品質檢查

| 端點 | 輸入與結果 |
| --- | --- |
| `GET /health` | 狀態與 `clothsy_mode` |
| `POST /garment/clean` | multipart `file`；JPEG data URL、輸出尺寸／大小、原圖尺寸與品質報告，找不到衣服時 `image=null` |
| `POST /person/check` | multipart `file`、`consent=true`、`adult_confirmed=true`；檢查人物數、全身關鍵點、模糊與解析度 |
| `GET /listings` | `offset`、`limit`（最多 48）；商品摘要與總數，無資料回傳空清單 |
| `POST /listings` | multipart `file`、`title`（1–120 字）、`size`、`price_cents`（正整數）；後端重新整理並保存 |
| `GET /listings/{id}` | 商品資料，刪除或不存在回傳 404 |
| `GET /listings/{id}/photo/{original\|cleaned}` | 兩版衣服 JPEG |
| `DELETE /listings/{id}` | 僅刊登 session 可移除，異站 Origin 拒絕 |
| `POST /tryon/listing/{id}` | multipart `person`、兩項同意；使用刊登原圖送試穿，title 取自刊登資料 |
| `GET /showcase` | 離線唯讀展示；未設定 `SHOWCASE_DIR` 時回 `configured=false`，資料損毀回 503 |
| `GET /showcase/{id}/{kind}` | 只提供 manifest 列出的圖，`kind` 限 `original`、`catalog`、`tryon-original`、`tryon-cleaned`、`tryon-pivot` |
| `GET /demo/mannequin` | 只在 mock 提供合成人偶 JPEG |
| `POST /tryon` | multipart `person`、`garment`、`consent=true`、`adult_confirmed=true`、選填 `title`；先檢查人物並跑衣服把關，通過後送原圖（縮放、轉正、轉 JPEG），再查快取與使用額度 |
| `GET /quota` | 總額度與目前 session 使用量 |

上架照的整理順序為 u2net 去背、連通區域外框裁切、等比縮放後置中放進 1200×1600 白底畫布（四周至少留白 8%）、JPEG 小於 4 MiB。小衣服也會放大到同一個框，讓同一賣場的商品照大小一致，解析度不足由 resolution 檢查把關。EXIF 方向會校正，輸出不沿用原圖 EXIF。輸入支援 JPEG／PNG／WebP。上架照只給商品列表和商品頁看；送 Clothsy 的是原圖縮放到長邊 1600、轉正後的 JPEG。預設檔案上限 15 MiB，解碼上限 50 MP。

報告每項含 `id`、`status=pass|warn|fail`、量測值、門檻與英文 `advice`；`score` 是通過程度平均，**任一項失敗封頂 40 分、只有警告封頂 89 分**，並非模型準確度。衣服檢查包含 Laplacian variance、衣服原始解析度、畫面佔比、邊緣裁切（碰 2 邊以上失敗、1 邊警告）、件數（含衣服模型認出上衣＋下身等多個類別）。

另做兩項完整性把關（`app/imaging/integrity.py`），只用 u2net 一張遮罩的形狀與信心：

| id | 抓什麼 | A/B 例子 |
| --- | --- | --- |
| `garment_outline` | u2net alpha 有 9.5% 以上的衣服面積落在中間值（模型分不清衣服與背景）：低光、窗簾或床單背景、皺成一團、被畫面切掉 | 27631694、37073368、12944791 |
| `no_extras` | 細長的衣架或掛桿落在衣服凸包內（opening 後消失的部分 ≥ 1%）；或衣服以外、不細長、面積 ≥ 1% 的道具，衣服頂端中央的掛鉤除外 | 14459666（衣架）、34156905（棉花球） |

找不到前景仍回傳完整基本五項。`threshold` 引擎沒有信心值，不做 `garment_outline`。人物缺少任一必要關鍵點會擋下送出；年齡與授權由使用者聲明，模型無法確認。

限制與過擬合風險：門檻只用 A/B 的 15 張圖庫照定出，樣本少，邊界又窄（輪廓信心通過的最高值 0.087、失敗的最低值 0.100，門檻 0.095 夾在中間），換一批照片很可能要重訂，15 張全對**不代表**在其他照片上一樣準。已知漏抓 8788679：白色掛桿在白牆前直直穿過衣服正面，遮罩裡和衣服連成一片，用細長形狀或直線偵測都分不出掛桿與條紋、印花，所以列為已知漏抓（測試用 strict xfail 記錄），不為它硬調門檻。相連／重疊衣服可能算成一件，分離配件可能算成多件，低紋理布料可能誤判模糊；MediaPipe 的可見關鍵點不代表找到了所有人物。這些檢查是拍攝提示，尚未做真人或實際二手衣資料集準確度驗證。

## Mock、快取與額度

`CLOTHSY_MODE=mock` 不連 Clothsy。`CLOTHSY_MOCK_SCENARIO` 可設為 `success`、`person_rejected`、`garment_rejected`、`failed`、`rate_limited`、`server_error`、`timeout`。成功結果是標示 MOCK 的幾何佔位圖，沒有真實試穿功能；mock 只保留識別碼與工作狀態，不保存上傳原圖。

SQLite 快取 key 是人物 JPEG、**實際選用的衣服 JPEG**、正規化 title 與 `original/cleaned` 輸入版本的 SHA-256 組合；Idempotency-Key 由同 key 推導。兩版即使位元組完全相同也不會互相繞過 mock 比較規則。命中不扣額度，新工作先保留額度，成功標記使用、錯誤退回。同程序同 key 的並行請求只建立一個工作；總數與 session 上限以 `BEGIN IMMEDIATE` 交易保護。

營運方在專案根目錄 `.env` 設定 `QUOTA_TOTAL`、`QUOTA_PER_SESSION`、`DB_PATH`、`CACHE_TTL_HOURS`（最多 24）、`CLEANUP_INTERVAL_SECONDS`（預設 60，最多 300）、`MAX_UPLOAD_MB`、`POSE_MODEL_PATH`、`SESSION_COOKIE_SECURE`、`CORS_ORIGINS`。session 使用 HttpOnly／SameSite cookie，跨站 POST／DELETE 另檢查 Origin。此本機示範沒有登入，清除 cookie 能建立新 session，因此每 session 上限不等於每人上限，總上限才是最後保護。

人物原圖只在處理記憶體或框架的上傳暫存存在，請求結束由框架關閉，不寫入應用資料表；商品原圖與整理圖則持久保存到刊登移除。SQLite 的試穿快取保存 hash、結果圖／URL 與延遲，額度帳本只含 hash、session 與計數。人物結果在後端啟動時立即清理，背景每 60 秒清除一次，提前一個週期到期，避免正常持續運作時超過 24 小時；`secure_delete=ON` 與 WAL truncate checkpoint 一併清除已刪的內容。即使沒有請求也會清理。瀏覽器人物 session 也會在 24 小時到期或撤回同意時清掉，重新回到背景頁籤時再檢查期限。人物相關回應標記 `Cache-Control: no-store`。

停機、主機休眠、排程故障時程式無法執行刪除，恢復後啟動清理；離線資料庫備份、使用者自行截圖／下載、OS／儲存裝置殘留或 live 上游副本不在本機排程能控制的範圍。**開放真人上傳或 live 前仍需營運方訂定備份、上游保存政策與排程失敗監控。** 此輪只以合成素材驗證。

## Live 介面與本輪界線

`CLOTHSY_MODE=live` 需要根目錄 `.env` 或環境變數的 `CLOTHSY_API_KEY`，沒有 key 會拒絕啟動；從根目錄或 `backend/` 啟動均讀同一份設定。這輪不設定 key、不執行 live 請求。依官方公開文件實作 `POST /images`、`POST /tryons` 與每 2.5 秒 `GET /tryons/{id}`，每個 POST 帶穩定 Idempotency-Key；429／5xx／連線錯誤使用指數退避與 jitter，完整遵守秒數與 HTTP 日期型 `Retry-After`，422 照片拒絕不重試並對應重拍訊息。HTTP client 預設 75 秒逾時，最低 70 秒，沒有使用 sync 端點。

live 回應欄位僅以 `httpx.MockTransport` 驗證，尚未對真實服務驗收。`LIVE_CREDIT_HARD_CAP` 預設 6，獨立持久化帳本記錄已用及待確認額度；逾時／斷線不退款，確認工作 `failed` 才釋放。`python -m scripts.live_quota` 在 `backend/` 查本機剩餘硬上限，`--reconcile` 只查已知工作、不建立試穿。放好 key 後，從 `backend/` 執行 `.\.venv\Scripts\python.exe -m scripts.smoke_live`，用自製 CC0 合成人偶與合成衣服跑一次並寫出延遲報告；人偶可能被 422 拒絕，腳本會停止。完整限制、素材調查與指令見[第三階段說明](docs/phase3-live.md)。

正式啟用前仍需 12 次／分鐘共用啟動限流、跨程序同 key 協調，並確認上游圖片與冪等期限；沒有 job id 的不明支出須由供應商確認。請維持單一 uvicorn worker，不能將本機原型直接開放到網際網路。本機帳本餘額不等於真實帳戶餘額。

本輪已包含買家頁、刊登與 mock 前後比較，不包含真人預先生成試穿圖庫、部署及投稿。公開 GitHub、部署或投稿前都需另外取得主人核准。

## 驗證

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy app
cd ../frontend
npm run typecheck
npm run lint
npm run build
```

`tests/test_ab_gate.py` 用 A/B 的 15 張照片（只存路徑和預期，圖片不進 Git）跑預設的 u2net 把關，8788679 以 strict xfail 記錄為已知漏抓；圖片目錄由 `THRIFTON_AB_GARMENTS`、模型由 `REMBG_HOME` 指定，任一缺少就自動跳過，約 20 秒。其他 pytest 使用合成圖片、假遮罩、假的 pose 與 HTTP transport，涵蓋把關、上架照、品質、輸出、刊登持久化／權限／刪除／分頁、120 字 title 傳遞、快取、並發、額度、mock 失敗、試穿送原圖、啟動／無請求排程清理，以及 live 介面重試／422 對應，不需模型下載或真實 API。第二階段結果與截圖索引見 [本輪驗證紀錄](docs/phase2-verification.md)，第一階段留在 [歷史驗證紀錄](docs/verification.md)。

## 授權

本專案程式碼採 [MIT License](LICENSE)。

## 第三方授權

| 元件 | 授權 | 來源 |
| --- | --- | --- |
| rembg | MIT | [專案與授權](https://github.com/danielgatis/rembg) |
| u2net／U²-Net 模型 | Apache-2.0 | [模型原始專案](https://github.com/xuebinqin/U-2-Net) |
| MediaPipe | Apache-2.0 | [專案與授權](https://github.com/google-ai-edge/mediapipe) |
| Next.js、React | MIT | [Next.js](https://github.com/vercel/next.js)、[React](https://github.com/facebook/react) |
| DM Sans 字型 | SIL OFL-1.1 | [字型與授權](https://github.com/google/fonts/tree/main/ofl/dmsans) |
| Libre Caslon Display 字型 | SIL OFL-1.1 | [字型與授權](https://github.com/google/fonts/tree/main/ofl/librecaslondisplay) |

衣服分割模型的評估（`u2net_cloth_seg`、Hugging Face 上的 SegFormer clothes 模型、BiRefNet）與不採用的原因見 [docs/licenses.md](docs/licenses.md)。本作品不下載也不使用 `u2net_cloth_seg`。

模型與第三方程式不納入 repo，安裝時依各自授權取得；此表不取代套件內的完整 LICENSE／NOTICE。UI 字型向 Google Fonts 取用 DM Sans／Libre Caslon Display，離線時使用本機襯線與無襯線字型，不影響照片整理。
