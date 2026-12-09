# ThriftOn

HackTheFashion Global'26 的二手衣照片整理原型。本輪提供賣家上傳、去背、裁切、白底商品照與品質報告。試穿服務預設為 **mock**，不需要 API key，不消耗 Clothsy 額度。

## 安裝與啟動

使用 Python 3.11／3.12、Node.js 20.9 以上與 npm，建議預留至少 3 GB 給套件、模型與建置產物。Windows 從此工作區執行 PowerShell：

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-lock.txt
Copy-Item ../.env.example .env
.\.venv\Scripts\python.exe scripts/download_models.py
$env:CLOTHSY_MODE = 'mock'
$env:GARMENT_REMOVER = 'rembg'
# 選填：空間不足時將模型放到其他磁碟。
# $env:U2NET_HOME = 'G:/temp/thrifton-models'
.\.venv\Scripts\python.exe -m uvicorn app.main:app_factory --factory --host 127.0.0.1 --port 8000
```

鎖檔包含測試工具，固定這次 Windows／Python 3.12 驗證的版本；原始依賴為 `requirements.txt`、`requirements-dev.txt`。Linux/macOS 將 `.venv\Scripts\python.exe` 換成 `.venv/bin/python`，若鎖檔有平台差異，改安裝 `requirements-dev.txt`。MediaPipe 固定在含 Pose Landmarker 的 0.10.35。

MediaPipe 模型約 6 MB；rembg 首次整理會下載約 176 MB 的 u2net，之後使用本機快取。模型下載需網路，推論本身不花額度。若暫時不下載 u2net，可以先用 `$env:GARMENT_REMOVER = 'threshold'` 啟動；這個替代引擎僅適用有對比的單色背景，供合成圖片開發使用，不能代表雜亂背景去背已驗收。

第二個終端機啟動前端：

```powershell
cd frontend
npm ci
Copy-Item .env.example .env.local
npm run dev
```

開啟 <http://127.0.0.1:3000>。前端以同源 `/api/garment/clean` 代理到後端，`BACKEND_URL` 只由 Next.js 伺服器讀取；前端沒有 Clothsy key。正式建置可用 `npm run build`、`npm run start`。

## 合成示範圖片

本輪不使用任何真人照片。以下指令產生單件衣服、多件衣服與空背景三種合成 JPEG，放在不納入 Git 的 `artifacts/`：

```powershell
cd backend
.\.venv\Scripts\python.exe -m scripts.make_demo
```

在賣家頁選擇 `artifacts/synthetic-shirt.jpg`，按「整理照片」，查看前後對照、五項品質檢查與下載連結。多件衣服與空背景會顯示重拍提示；失敗時保留已選照片，可以直接重試。

## API 與品質檢查

| 端點 | 輸入與結果 |
| --- | --- |
| `GET /health` | 狀態與 `clothsy_mode` |
| `POST /garment/clean` | multipart `file`；JPEG data URL、輸出尺寸／大小、原圖尺寸與品質報告，找不到衣服時 `image=null` |
| `POST /person/check` | multipart `file`；MediaPipe 檢查人物數與全身關鍵點，另檢查模糊與解析度 |
| `POST /tryon` | multipart `person`、`garment`、`consent=true`、`adult_confirmed=true`、選填 `title`；先檢查人物並整理衣服，再查快取與使用額度 |
| `GET /quota` | 總額度與目前 session 使用量 |

整理順序為 rembg/u2net 去背、alpha 遮罩連通區域外框裁切、6% 邊距、補白、長邊最多 1600 px、JPEG 小於 4 MiB。小圖不放大，EXIF 方向會校正，輸出不沿用原圖 EXIF。輸入支援 JPEG／PNG／WebP，送 Clothsy 前一律轉成 JPEG。預設檔案上限 15 MiB，解碼上限 50 MP。

報告每項含 `id`、`status=pass|warn|fail`、量測值、門檻與英文 `advice`；`score` 是通過程度平均，並非模型準確度。衣服檢查包含 Laplacian variance、衣服原始解析度、畫面佔比、是否被邊緣切掉、主要連通區域數。找不到前景仍回傳完整五項。人物缺少任一必要關鍵點會擋下送出；年齡與授權由使用者聲明，模型無法確認。

限制：相連／重疊衣服可能算成一件，分離配件可能算成多件，低紋理布料可能誤判模糊；MediaPipe 的可見關鍵點不代表找到了所有人物。這些檢查是拍攝提示，尚未做真人或實際二手衣資料集準確度驗證。

## Mock、快取與額度

`CLOTHSY_MODE=mock` 不連 Clothsy。`CLOTHSY_MOCK_SCENARIO` 可設為 `success`、`person_rejected`、`garment_rejected`、`failed`、`rate_limited`、`server_error`、`timeout`。成功結果是標示 MOCK 的幾何佔位圖，沒有真實試穿功能；mock 只保留識別碼與工作狀態，不保存上傳原圖。

SQLite 快取 key 是人物 JPEG、**整理後衣服 JPEG** 與正規化 title 的 SHA-256 組合；Idempotency-Key 由同 key 推導。命中不扣額度，新工作先保留額度，成功標記使用、錯誤退回。同程序同 key 的並行請求只建立一個工作；總數與 session 上限以 `BEGIN IMMEDIATE` 交易保護。

營運方在後端 `.env` 設定 `QUOTA_TOTAL`、`QUOTA_PER_SESSION`、`DB_PATH`、`CACHE_TTL_HOURS`、`MAX_UPLOAD_MB`、`POSE_MODEL_PATH`、`SESSION_COOKIE_SECURE`、`CORS_ORIGINS`。session 使用 HttpOnly／SameSite cookie，跨站 POST 另檢查 Origin。此本機示範沒有登入，清除 cookie 能建立新 session，因此每 session 上限不等於每人上限，總上限才是最後保護。

原圖只在處理記憶體或上傳暫存存在，不寫入應用資料表。SQLite 只存 hash、額度與試穿結果。快取過期目前在讀取時清除；停機或無請求時不會主動清理，尚未提供嚴格 24 小時刪除保證。**開放真人上傳前需補上持續清理與資料保存政策**，包含 WAL、備份及上游保存範圍。

## Live 介面與本輪界線

`CLOTHSY_MODE=live` 需要後端 `CLOTHSY_API_KEY`，沒有 key 會拒絕啟動。這輪不設定 key、不執行 live 請求。依任務提供的契約實作 `POST /images`、`POST /tryons` 與每 2.5 秒 `GET /tryons/{id}`，每個 POST 帶穩定 Idempotency-Key；429／5xx／連線錯誤使用指數退避與 jitter，數字型 `Retry-After` 優先，422 照片拒絕對應英文重拍訊息。HTTP client 預設 75 秒逾時，沒有使用 sync 端點。

live 回應欄位僅以 `httpx.MockTransport` 驗證，尚未對真實服務驗收。逾時後上游工作可能仍在執行，本機退額度不能證明上游已退款。正式啟用前需補工作狀態對帳、12 次／分鐘共用啟動限流、跨程序同 key 協調，並確認上游圖片與冪等期限。請維持單一 uvicorn worker，不能將本機原型直接開放到網際網路。

本輪不包含買家頁、刊登、預先生成試穿圖庫、前後對照實驗、部署及投稿。公開 GitHub、部署或投稿前都需另外取得主人核准。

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

pytest 使用合成圖片、假的 pose 與 HTTP transport，涵蓋品質、輸出、快取、並發、總額度／session 上限、mock 失敗及 live 介面重試／422 對應，不需模型下載或真實 API。實際執行結果與界線見 [驗證紀錄](docs/verification.md)。

## 第三方授權

| 元件 | 授權 | 來源 |
| --- | --- | --- |
| rembg | MIT | [專案與授權](https://github.com/danielgatis/rembg) |
| u2net／U²-Net 模型 | Apache-2.0 | [模型原始專案](https://github.com/xuebinqin/U-2-Net) |
| MediaPipe | Apache-2.0 | [專案與授權](https://github.com/google-ai-edge/mediapipe) |
| Next.js、React | MIT | [Next.js](https://github.com/vercel/next.js)、[React](https://github.com/facebook/react) |
| DM Sans 字型 | SIL OFL-1.1 | [字型與授權](https://github.com/google/fonts/tree/main/ofl/dmsans) |

模型與第三方程式不納入 repo，安裝時依各自授權取得；此表不取代套件內的完整 LICENSE／NOTICE。UI 字型向 Google Fonts 取用 DM Sans，離線時使用系統字型，不影響照片整理。
