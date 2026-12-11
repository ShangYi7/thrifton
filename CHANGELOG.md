# Changelog

## 更新日期：2026-12-11（v0.3.3）

### 建置並部署免費 Hugging Face Static Space 離線展示頁，補齊 GitHub README 英文快速啟動步驟

- **現象**：Hugging Face 免費帳號建立 Docker Space 會回傳 `402 Payment Required`（`cpu-basic` 需 PRO 訂閱），依主人決定改部署免費 HF Static Space（`https://huggingface.co/spaces/ShangYi7/thrifton`、直連 `https://shangyi7-thrifton.static.hf.space`），不需 API key、不呼叫 live 試穿、消耗 0 次額度。頁面全英文展示 6 組精選預先記錄範例（3 組被把關攔下附原因與重拍建議、3 組通過附 1200×1600 白底上架照與原圖 Clothsy 試穿結果），清楚標示 Pexels 衣服照來源、AI 虛構人物與預先跑好聲明，並於頁首提供 GitHub 連結與本機自帶 key 跑 live 版步驟連結。
- **技術細節**：
  - 新增 `backend/scripts/build_static_space.py`：從離線 showcase manifest 產生純靜態展示站（`index.html`、`styles.css`、`README.md` 與 6 組共 18 張圖片），沿用專案編輯選物色彩與排版；不含任何 API key、本機路徑或真人照片。
  - 更新 `README.md`：頁首補上 Hugging Face Static Space 與 GitHub 連結，新增英文 `## Run Live Locally` 步驟段落（供 Space 頁首按鈕直達），並更新部署說明區分免費 Static Space 與完整動態 Docker 版。
  - 新增瀏覽器實際驗證截圖：`docs/screenshots/hf-space-1440.png`、`docs/screenshots/hf-space-390.png`。
- **驗證**：`ruff check .`、`ruff format --check .`、`mypy app scripts`（33 個檔案）通過；靜態包審計 0 中文／0 本機路徑／0 密鑰；以本機 Chrome（playwright-core）開啟 `https://shangyi7-thrifton.static.hf.space` 於 1440×900 與 390×844 實測皆回 HTTP 200、0 console/page errors、18/18 張圖片完整載入、無水平溢出（`scrollWidth == innerWidth`），並完成截圖目視檢查。
- **修改檔案**：
  - `CHANGELOG.md`
  - `README.md`
  - `backend/scripts/build_static_space.py`
  - `docs/screenshots/hf-space-1440.png`
  - `docs/screenshots/hf-space-390.png`

## 更新日期：2026-12-11（v0.3.2）

### 支援單容器 Docker Space 部署、Live 模式額度顯示與耗盡自動範例展示，並完成公開發布清理

- **現象**：網站前端原本寫死 mock 提示與合成人偶按鈕、沒有顯示剩餘試穿額度，額度用完也不會自動切換範例展示；同時缺乏單一容器部署檔、MIT 授權檔，部分測試與文件含有本機絕對路徑，無法直接公開推上 GitHub 與部署至 Hugging Face Spaces。現在整站可打包為單一 Docker 容器（port 7860，建置期預下載 MediaPipe 與 `u2net` 模型），Live 模式自動顯示剩餘全站與單一 session 額度、隱藏合成人偶按鈕，額度用完自動內嵌顯示把關與原圖試穿範例（標註 Pexels 來源與 AI 虛構人物），Space 重啟時自動重建 SQLite 並播種三件 CC0 示範商品。
- **技術細節**：
  - 後端設定與啟動：`backend/app/config.py` 新增 `session_cookie_samesite`（`none` 時強制 `session_cookie_secure=True`）、`auto_seed_demo`（預設 `False` 不影響本機空狀態），並自動讀取 `SPACE_HOST` 加入 `cors_origins`；`backend/app/demo.py` 抽出 `DEMO_LISTINGS` 與 `seed_demo_listings` 供 `backend/scripts/seed_demo.py` 與 `backend/app/main.py` 共用；`backend/app/main.py` 於 `lifespan` 空資料庫時依 `auto_seed_demo` 自動播種，且 `_quota_response` 在 `LiveClothsyClient` 下同步納入 `LiveQuotaLedger` 的 `hard_cap` 與 `used + pending`。
  - 前端 Live 與範例展示：新增 `frontend/components/ModeBanner.tsx`（頂部公告列動態讀 `/api/health` 與 `/api/quota`）與 `frontend/components/FallbackShowcase.tsx`（額度耗盡時自動呈現把關攔下 vs 通過＋原圖試穿成功範例，標示 Pexels 作者連結與 Clothsy AI 虛構人物聲明）；更新 `frontend/components/TryOnPanel.tsx`、`frontend/lib/api.ts`、`frontend/app/layout.tsx`、`frontend/components/ProductDetail.tsx`、`frontend/app/compare/page.tsx`、`frontend/lib/messages.ts`、`frontend/app/globals.css`；`frontend/next.config.ts` 新增條件式 `output: "standalone"` 與 `experimental.proxyTimeout: 240_000`（防止首次 CPU u2net 載入與 live 輪詢觸發 30 秒代理超時）。
  - Docker 與授權：新增 `Dockerfile`（多階段建置、非 root UID 1000、build 階段預下載 MediaPipe 與 `rembg u2net`）、`.dockerignore`、`docker/start.sh`（自動建立 `/tmp/thrifton-data`、自動偵測 `/app/showcase-data/manifest.json` 與 `SPACE_HOST`、啟動單一 uvicorn worker 與 Next.js standalone server）、`showcase-data/.gitkeep`、根目錄 `LICENSE`（MIT）；`.gitignore` 忽略 `showcase-data/*`（保留 `.gitkeep`）。
  - 公開前清理與文件：移除 `.env.example`、`README.md`、`backend/tests/test_ab_gate.py`、`docs/ab-results.md`、`docs/ab-sources.md`、`docs/pivot-results.md`、`docs/verification.md`、`CHANGELOG.md` 中的本機絕對路徑字串；`README.md` 補充 Pexels 衣服照與 AI 虛構人物來源聲明、Docker／Hugging Face Spaces 部署與 ephemeral storage／24 小時清理行為、MIT 授權說明。
  - 測試：`backend/tests/test_config.py` 新增 `SPACE_HOST` 與 `SameSite=none` 驗證測試；`backend/tests/test_api.py` 新增 `auto_seed_demo` 與 live hard cap 額度端點測試。
- **驗證**：後端 `ruff check .`、`ruff format --check .`、`mypy app scripts`（32 個檔案）、`pytest -q`（148 passed, 15 skipped — `THRIFTON_AB_GARMENTS` 未設時略過）全數通過；前端 `npm run typecheck`、`npm run lint`（0 warnings）、`npm run build`（標準與 standalone 模式）全數通過；本機 Docker build（`thrifton:local`）與容器內端對端實測通過（`/api/health`、`/api/listings` 自動播種 3 筆、`/api/quota`、`/`、`/sell`、`/compare`、`/products/[id]` 皆回 200；容器內預下載 `u2net` 去背首次 33.66s、第二次 0.74s 回 200 1200×1600）；工作樹關鍵字掃描 0 筆本機路徑與密鑰。
- **修改檔案**：
  - `.dockerignore`
  - `.env.example`
  - `.gitignore`
  - `CHANGELOG.md`
  - `Dockerfile`
  - `LICENSE`
  - `README.md`
  - `backend/app/config.py`
  - `backend/app/demo.py`
  - `backend/app/main.py`
  - `backend/scripts/seed_demo.py`
  - `backend/tests/test_ab_gate.py`
  - `backend/tests/test_api.py`
  - `backend/tests/test_config.py`
  - `docker/start.sh`
  - `docs/ab-results.md`
  - `docs/ab-sources.md`
  - `docs/pivot-results.md`
  - `docs/verification.md`
  - `frontend/app/compare/page.tsx`
  - `frontend/app/globals.css`
  - `frontend/app/layout.tsx`
  - `frontend/components/FallbackShowcase.tsx`
  - `frontend/components/ModeBanner.tsx`
  - `frontend/components/ProductDetail.tsx`
  - `frontend/components/TryOnPanel.tsx`
  - `frontend/lib/api.ts`
  - `frontend/lib/messages.ts`
  - `frontend/next.config.ts`
  - `showcase-data/.gitkeep`

## 更新日期：2026-12-11（v0.3.1）

### 試穿改送賣家原圖、拿掉沒有授權的衣服模型，把關不再漏攔衣架與棉花球

- **現象**：A/B 和第一輪重測都顯示 Clothsy 吃原圖比較準，但流程還在送白底整理圖，介面也暗示整理圖讓試穿更準；預設的 `u2net_cloth_seg` 權重沒有標授權，不能放進公開參賽作品；把關誤攔 37704840、對 34156905 的棉花球只給警告。現在把關通過後送 Clothsy 的是原圖（只縮放、轉正、轉 JPEG），白底照只用在商品列表與商品頁；預設改回 u2net（Apache-2.0）；15 張 A/B 照片攔下 5 張、誤攔 0 張，8788679 的掛桿仍漏抓並記為已知漏抓。沒有花試穿額度。
- **技術細節**：
  - `backend/app/main.py`：`listing_run` 一律用刊登時存的原圖、`source_variant="original"`；`POST /tryon/listing/{id}` 移除 `variant` 欄位；`POST /tryon` 把關通過後改送 `prepare_photo_for_upload(garment_raw)`；移除 `POST /compare/{id}`。`app/clothsy/mock.py` 移除「原圖 75% 被拒」示範規則；`base.py`、`storage.py`、`tryon_service.py` 的 `source_variant` 預設改為 `original`。
  - `backend/app/imaging/background.py`：只保留 u2net，`Segmentation` 改為 `cutout`＋`from_model`（alpha 是否為模型機率）。`backend/app/config.py`：`GARMENT_REMOVER` 只接受 `u2net|threshold`，預設 `u2net`；`rembg` 對應 `u2net`，`cloth_seg` 直接拒絕並說明權重沒有授權。
  - `backend/app/imaging/integrity.py` 重寫成只看一張遮罩：`garment_outline`（alpha 介於 40–215 的像素 ÷ 衣服面積 ≥ 0.095 失敗）、`no_extras`（opening 後消失的細長部分落在衣服凸包內 ≥ 1% 判衣架；衣服以外、不細長、≥ 1% 且不在頂端中央掛鉤位置的區塊判道具）。`garment_recognized`、`garment_intact` 移除。`pipeline.py` 改接新介面。
  - 前端：`TryOnPanel.tsx` 移除整理圖／原圖選項與比較模式，改說明試穿使用賣家原圖；`lib/api.ts` 移除 `compareSchema`；`globals.css` 移除比較模式與選項樣式；`ProductDetail.tsx`、`app/sell/page.tsx`、`lib/messages.ts`、`app/compare/page.tsx` 改寫文字，`/compare` 第三張圖改顯示已記錄的原圖試穿。
  - 腳本：`ab_experiment.py`、`pivot_retest.py`、`build_showcase.py` 改用 u2net；展示資料重建（5 Stopped／10 Cleared），`docs/showcase-items.json` 說明同步更新。
  - 文件：新增 `docs/licenses.md`（u2net／rembg 授權、cloth_seg 與 SegFormer clothes 模型為何不採用）；`README.md`、`.env.example`、`docs/pivot-results.md`（新增第二輪結果與過擬合風險）。
  - 測試：先改 `tests/fixtures/ab_gate_cases.json` 與 `tests/test_ab_gate.py`（修之前 3 張不符），8788679 以 strict xfail 記錄；`test_integrity.py` 改為輪廓信心、柔邊不誤判、衣架、掛鉤、道具、雜點、threshold 無輪廓檢查、門檻邊界；`test_buyer_flow.py` 新增商品試穿與 `/tryon` 都送原圖、`/compare` 已移除、mock 不拒原圖；`test_api.py` 新增 `cloth_seg` 被拒、舊值對應。
- **驗證**：pytest 159 通過、1 xfailed（含 15 張真實照片把關，既有棄用警告 1 項）；ruff check、ruff format --check、mypy（app、scripts）通過；前端 typecheck、lint、build 通過。以本機 Chrome（playwright-core）實際操作 `/sell`、`/compare`、商品頁試穿的 1440 與 390px，無水平溢出、無 console error，截圖更新於 `docs/screenshots/pivot-*.png`，新增 `pivot-product-tryon-*.png`。根目錄未追蹤的 `.env` 改為 `GARMENT_REMOVER=u2net`。未 push、未部署。
- **修改檔案**：
  - `.env.example`
  - `CHANGELOG.md`
  - `README.md`
  - `backend/app/clothsy/base.py`
  - `backend/app/clothsy/mock.py`
  - `backend/app/config.py`
  - `backend/app/imaging/background.py`
  - `backend/app/imaging/integrity.py`
  - `backend/app/imaging/pipeline.py`
  - `backend/app/main.py`
  - `backend/app/storage.py`
  - `backend/app/tryon_service.py`
  - `backend/pyproject.toml`
  - `backend/scripts/ab_experiment.py`
  - `backend/scripts/build_showcase.py`
  - `backend/scripts/pivot_retest.py`
  - `backend/tests/fixtures/ab_gate_cases.json`
  - `backend/tests/test_ab_gate.py`
  - `backend/tests/test_api.py`
  - `backend/tests/test_buyer_flow.py`
  - `backend/tests/test_integrity.py`
  - `docs/licenses.md`
  - `docs/pivot-results.md`
  - `docs/showcase-items.json`
  - `docs/screenshots/pivot-*.png`
  - `frontend/app/compare/page.tsx`
  - `frontend/app/globals.css`
  - `frontend/app/sell/page.tsx`
  - `frontend/components/ProductDetail.tsx`
  - `frontend/components/TryOnPanel.tsx`
  - `frontend/lib/api.ts`
  - `frontend/lib/messages.ts`
  - `frontend/package.json`
  - `frontend/package-lock.json`

## 更新日期：2026-12-11（v0.3.0）

### 轉向：試穿前把關攔下會失敗的衣服照，通過的才輸出白底上架照

- **現象**：A/B 顯示整理後 2 勝 9 平 4 敗，而且舊去背會留下衣架、把窗簾和棉花球切進來，甚至刪掉衣身仍拿 100 分。現在賣家上傳後先看把關結果，會失敗的照片在花額度前就建議重拍並說明原因；通過的照片輸出固定 1200×1600 白底置中上架照，才能刊登給買家試穿。A/B 的 15 張中攔下 5 張（含 1 張誤攔 37704840），漏抓 8788679 的掛桿。指定的 6 組重測中 4 組被攔下省下 4 次額度，送出的 2 組仍輸給原圖（0 勝 0 平 2 敗）；帳戶 68 → 66，本機硬上限剩 6，未調高上限。`/compare` 改為不花額度的離線唯讀展示。
- **技術細節**：
  - `app/imaging/background.py` 改成 `GarmentSegmenter` 協定與 `Segmentation` 結果：`RembgSegmenter` 同時跑 `u2net_cloth_seg`（全圖＋主體外框外擴 25% 裁切，取聯集）與 `u2net`，`cutout` 依設定取衣服遮罩或舊的主體遮罩；類別面積只算不重疊像素，避免同一件衣服被兩次預測標成不同類別而算成兩件。`ThresholdRemover` 沒有衣服模型，不做完整性檢查。
  - 新增 `app/imaging/integrity.py`：比對衣服與主體遮罩，產生 `garment_recognized`、`garment_outline`（衣服遮罩有 15% 以上不在主體上）、`garment_intact`（切出區域少於衣服 85%）、`no_extras`（非衣服像素 ≥ 4% 或細長物橫過衣服凸包為失敗；≥ 1% 或有物件貼著衣服、不在頂端掛鉤位置為警告）。認不出衣服時只回報該項。
  - `app/imaging/quality.py`：任一失敗分數封頂 40、只有警告封頂 89；`framing` 碰 2 邊以上改為失敗、1 邊警告。`app/imaging/pipeline.py`：件數加入衣服類別數，輸出改為 `compose_catalog` 固定 3:4 畫布、留白 8%、置中。
  - `app/config.py`：`GARMENT_REMOVER` 改為 `cloth_seg|u2net|threshold`（預設 `cloth_seg`，舊值 `rembg` 對應 `u2net`），新增 `REMBG_HOME`、`SHOWCASE_DIR`。模型目錄透過 `REMBG_HOME` 指定於 repo 外。
  - 新增 `app/showcase.py` 與 `GET /showcase`、`GET /showcase/{id}/{kind}`：只讀營運方指定資料夾，編號白名單格式、種類固定、必須列在 manifest，路徑解析後再確認仍在資料夾內；未設定回 `configured=false`，資料損毀回 503。
  - `scripts/ab_experiment.py` 抽出 `submit_once` 共用付費送出；新增 `scripts/pivot_retest.py`（只送把關通過的上架照，上限 12 次，重跑不重送）與 `scripts/build_showcase.py`。
  - 前端：`/sell` 在照片前顯示把關卡片與原因，未通過不能下載上架照或刊登；`/compare` 改為 Stopped／Cleared 離線展示；導覽與商品頁連結改指向把關展示；新增 check 標籤文字。
  - 測試：`tests/test_ab_gate.py` 用 15 張 A/B 照片（`tests/fixtures/ab_gate_cases.json` 只存檔名與預期）在兩種模式各跑一次，沒有圖片或模型時跳過；修之前在 93c67ff 舊流程下 5 張不符。新增 `test_integrity.py`（合成遮罩重現衣身被刪、衣架、道具、窗簾、多類別、上架照置中留白）、`test_showcase.py`、重測腳本不送攔下照片的測試。
- **驗證**：pytest 170 項通過（含 30 項真實照片把關，既有棄用警告 1 項）、ruff check／format --check、mypy（app、scripts，33 個來源檔）、前端 typecheck／lint／build 全數通過。以本機 Chrome（playwright-core）實際操作 `/sell` 與 `/compare` 的 1440 與 390px，無水平溢出、無 console error，截圖存於 `docs/screenshots/pivot-*.png`。根目錄未追蹤的 `.env` 改為 `GARMENT_REMOVER=cloth_seg` 並加上 `REMBG_HOME`、`SHOWCASE_DIR`。未 push、未部署。`u2net_cloth_seg` 權重的商用授權尚未確認。
- **修改檔案**：
  - `.env.example`
  - `CHANGELOG.md`
  - `README.md`
  - `backend/app/config.py`
  - `backend/app/imaging/__init__.py`
  - `backend/app/imaging/background.py`
  - `backend/app/imaging/integrity.py`
  - `backend/app/imaging/pipeline.py`
  - `backend/app/imaging/quality.py`
  - `backend/app/listings.py`
  - `backend/app/main.py`
  - `backend/app/showcase.py`
  - `backend/pyproject.toml`
  - `backend/scripts/ab_experiment.py`
  - `backend/scripts/build_showcase.py`
  - `backend/scripts/pivot_retest.py`
  - `backend/tests/fixtures/ab_gate_cases.json`
  - `backend/tests/test_ab_experiment.py`
  - `backend/tests/test_ab_gate.py`
  - `backend/tests/test_garment_pipeline.py`
  - `backend/tests/test_integrity.py`
  - `backend/tests/test_showcase.py`
  - `docs/pivot-measurements.json`
  - `docs/pivot-results.md`
  - `docs/screenshots/pivot-compare-cleared-1440.png`
  - `docs/screenshots/pivot-compare-cleared-390.png`
  - `docs/screenshots/pivot-compare-stopped-1440.png`
  - `docs/screenshots/pivot-compare-stopped-390.png`
  - `docs/screenshots/pivot-sell-cleared-1440.png`
  - `docs/screenshots/pivot-sell-cleared-390.png`
  - `docs/screenshots/pivot-sell-retake-1440.png`
  - `docs/screenshots/pivot-sell-retake-390.png`
  - `docs/showcase-items.json`
  - `frontend/app/compare/page.tsx`
  - `frontend/app/globals.css`
  - `frontend/app/layout.tsx`
  - `frontend/app/page.tsx`
  - `frontend/app/sell/page.tsx`
  - `frontend/components/ProductDetail.tsx`
  - `frontend/lib/api.ts`
  - `frontend/lib/messages.ts`
  - `frontend/package-lock.json`
  - `frontend/package.json`

## 更新日期：2026-12-11

### 完成 15 組衣服原圖與整理後的真實 A/B，未證明整理後普遍更準

- **現象**：先前只有合成衣服的兩次成功紀錄，不能證明二手衣困難照片先整理就比較準。本輪下載 23 張 Pexels License 候選，選定 15 張、品質拒絕 4 張、人工排除 4 張，固定同一虛構成年人完成 30 次真實 Clothsy 試穿，全部成功產圖；人工目視結果為整理後勝 2 組、平手 9 組、原圖勝 4 組，包含窗簾變假蕾絲、棉花球上肩及毛衣衣身被誤刪等退步案例。
- **技術細節**：新增離線 `ab_experiment` 指令沿用正式 rembg 與品質檢查、共用 live 帳本和冪等鍵；每輪最多 32 次、API 請求間隔至少 5.1 秒、422 不重試，逐筆保存不含憑證的 HTTP 與延遲紀錄。`TimedLiveClient` 增加可選 request hook，供實驗注入間距，既有煙霧行為維持不變；新增 `scripts/__init__.py` 固定可重用指令的模組名稱。`ab_review` 產生四欄圖、固定區域 CIELAB 色差與圖片 SHA256，所有圖片留在 repo 外。根目錄未追蹤的 `.env` 將 `LIVE_CREDIT_HARD_CAP` 從 6 改為 40，未換帳本；帳戶 98 → 68，本機剩 8。`/compare` 尚無離線匯入契約，接線需求記於報告，未改 UI 或刊登資料。
- **驗證**：pytest 121 項通過（既有棄用警告 1 項）、ruff check／format、mypy（28 個來源檔）、前端 typecheck／lint／build 全數通過；真實 30 次回圖與 15 張四欄對照圖均已目視。未做 UI 瀏覽器驗收，未 push、部署或發布圖片；版號不變。
- **修改檔案**：
  - `CHANGELOG.md`
  - `backend/scripts/__init__.py`
  - `backend/scripts/ab_experiment.py`
  - `backend/scripts/ab_review.py`
  - `backend/scripts/smoke_live.py`
  - `backend/tests/test_ab_experiment.py`
  - `docs/ab-artifacts.json`
  - `docs/ab-color-measurements.json`
  - `docs/ab-color-rois.json`
  - `docs/ab-measurements.json`
  - `docs/ab-results.md`
  - `docs/ab-scores.json`
  - `docs/ab-sources.md`
  - `docs/plans/2026-12-11-ab-experiment.md`

### 使用 Gemini Nano Banana 3 自然場景虛構人物照完成兩次真實 Clothsy 試穿

- **現象**：前兩次實測中合成人偶與半身照皆遭 Clothsy 422 `PERSON_PHOTO_REJECTED` 拒絕，未能驗證完整試穿與下載流程。改以 Gemini Nano Banana 3 生成自然真實場景（淺景深）的完全虛構成年人全身照後，第 1 張（明亮客廳場景虛構男性）搭配衣服原圖與整理後衣服各實跑 1 次，**兩次皆試穿成功**（平均延遲 18.58 秒），帳戶額度由 100 降為 98（花費 2 次），本機硬上限剩 4。
- **技術細節**：實測完整驗證 `POST /images`（201：`expiresAt`、`id`）、`POST /tryons`（202：`id`、`pollUrl`、`status="pending"`）、`GET /tryons/{id}`（200：`id`、`resultUrl`、`status`，前 3 次 `pending` 含空 `resultUrl`，第 4 次 `success`）與 `resultUrl` 形狀（`https://api.clothsyai.fabricvton.com/i/<token 76 字元>`，GET 回 200 `image/jpeg` 1200×1600）。現有 `LiveClothsyClient` 與 `scripts/smoke_live.py` 完全相容，未改動產品 client；在 `backend/tests/test_live_client.py` 新增 `test_live_contract_matches_observed_clothsy_responses` 鎖定實測回應契約。新增 `docs/synthetic-people.md` 記錄模型、生成時間與提示詞（不含圖片與本機路徑），並更新 `docs/phase3-live.md`。
- **驗證**：pytest 116 項通過（既有 Starlette/httpx 棄用警告 1 項），ruff check、ruff format --check、mypy（app、scripts）全數通過。
- **修改檔案**：
  - `CHANGELOG.md`
  - `backend/tests/test_live_client.py`
  - `docs/phase3-live.md`
  - `docs/smoke-live-20261211T065014985890.json`
  - `docs/smoke-live-20261211T065107451879.json`
  - `docs/synthetic-people.md`

### 煙霧測試可指定 repo 外的人物照與衣服版本；主人照片仍被上游拒絕

- **現象**：煙霧腳本原本只能送合成人偶與整理後衣服，無法比較原圖和整理後衣服，也無法安全使用私人照片。用主人照片實跑一次，`POST /tryons` 回 422 `PERSON_PHOTO_REJECTED`，帳戶額度 100 未變，依指示停止，沒有跑整理後衣服那次。
- **技術細節**：`scripts/smoke_live.py` 新增 `SmokeOptions` 與 `--person`、`--garment original|cleaned`、`--results-dir`；指定人物照時照片與結果資料夾都必須在 repo 外，否則送出前拒絕；人物照只在記憶體轉 JPEG。冪等鍵帶入衣服版本。`TimedLiveClient` 用 httpx response hook 記錄路徑樣板、狀態碼、回應欄位名稱與 `status`；報告只寫 `resultUrl` 的形狀，不寫 token、私人路徑或檔名。實測上傳回應多 `expiresAt`，422 為頂層 `code`＋字串 `error`，現有 client 解析相容，未改 client。
- **驗證**：pytest 115 項通過（既有棄用警告 1 項），ruff check、ruff format、mypy（app、scripts）通過。
- **修改檔案**：
  - `CHANGELOG.md`
  - `backend/scripts/smoke_live.py`
  - `backend/tests/test_smoke_live.py`
  - `docs/phase3-live.md`
  - `docs/smoke-live-20261211T064307502086.json`

### 第一次真實 Clothsy 呼叫：key 有效，合成人偶被上游拒絕

- **現象**：用主人的 key 跑 `scripts.smoke_live`。`GET /account` 回 200、額度 100（key 專屬配額）；兩張圖上傳成功；`POST /tryons` 回 422 `PERSON_PHOTO_REJECTED`，合成人偶不被接受。試穿前後帳戶額度都是 100，422 沒有扣款；本機帳本記為 `refunded=1`。
- **技術細節**：上傳 id 與 422 錯誤碼格式與現有 client／mock 相符，未改程式。圖庫沒有第二張合成人物，依指示未換圖重試。成功回應與 `resultUrl` 格式仍未實測。
- **修改檔案**：
  - `CHANGELOG.md`
  - `docs/phase3-live.md`
  - `docs/smoke-live-20261211T062815486697.json`

### live 試穿遇到逾時仍保留額度，並可從本機查帳

- **現象／功能目標**：從不同目錄啟動會讀到不同 `.env`；上游逾時後本機直接退款可能低估支出。現在統一讀根目錄設定，並以獨立 live 帳本限制真正的建立呼叫。
- **技術細節／資料庫**：新增 SQLite `live_credits` 的冪等鍵、工作 id 與 `pending/used/refunded`；建立前以 `BEGIN IMMEDIATE` 保留額度，成功計費、確認失敗或明確拒絕才釋放，未知結果持續占額。跨請求重送已知工作只做 GET；沒有 id 的 pending 拒絕重新建立，避免冪等期限後重複扣款。`LIVE_CREDIT_HARD_CAP` 預設 6，`LIVE_CREDIT_DB_PATH` 相對根目錄定位；mock/session 帳本維持原行為。
- **API／設定**：保留上傳→非同步建立→每 2.5 秒輪詢；timeout 最低 70 秒，上傳最多 4 MiB，補上 `IMAGE_REJECTED` 重拍提示；429／5xx 指數退避遵守完整秒數及 HTTP 日期 `Retry-After`。產品流程與煙霧腳本共用輸入版本 hash 產生冪等鍵。
- **本機指令**：`scripts.live_quota` 查詢硬上限餘額，`--reconcile` 只查已知工作；`scripts.smoke_live` 先驗證 key／額度，再以自製 CC0 合成人偶與整理後衣服執行一次，記錄分段延遲及固定錯誤碼，結果圖僅寫入忽略的 `data/`。本輪未執行真實呼叫。
- **素材／界線**：查閱官方 API、快速入門、完整範例，未找到可確認合法使用的官方人物素材；不下載網路真人照。上游可能拒絕合成人偶；真實帳戶餘額、成功圖及延遲仍待驗證。修訂版等級，未發布或變更發布版號。
- **驗證**：pytest 112 項通過（既有棄用警告 1 項），ruff、mypy（含 scripts）、前端 typecheck／lint／build 通過；本機 CLI 顯示已用 0、待確認 0、硬上限剩餘 6。未 push、部署或消耗額度。
- **修改檔案**：
  - `.env.example`
  - `.gitignore`
  - `CHANGELOG.md`
  - `README.md`
  - `backend/app/clothsy/__init__.py`
  - `backend/app/clothsy/base.py`
  - `backend/app/clothsy/live.py`
  - `backend/app/config.py`
  - `backend/app/live_quota.py`
  - `backend/app/storage.py`
  - `backend/app/tryon_service.py`
  - `backend/scripts/live_quota.py`
  - `backend/scripts/smoke_live.py`
  - `backend/tests/test_config.py`
  - `backend/tests/test_live_client.py`
  - `backend/tests/test_live_quota.py`
  - `backend/tests/test_smoke_live.py`
  - `docs/phase3-live.md`

## 更新日期：2026-12-09

### 買家可瀏覽刊登、試穿與比較兩版商品照片（0.2.0）

- **現象／功能目標**：原本只能下載整理照片；現在賣家可填標題、尺寸與價格刊登，買家可瀏覽商品並比較原圖／整理圖的 mock 試穿。
- **資料庫**：新增 SQLite `listings`，保存刊登 session、120 字內 title、尺寸、美元分價格、兩版 JPEG 與時間；刊登重做品質檢查，刪除權限在 service 驗證。title 原樣送入 Clothsy，兩版輸入分開快取與冪等 key。
- **試穿／比較**：人物同意與成年確認在品質檢查與試穿再次檢查；共用單次／比較上傳流程，顯示即時秒數、生成延遲與快取標記。422、額度耗盡、限流、生成失敗與空清單／載入失敗／商品移除各自顯示英文提示，失敗保留照片並可重新品質檢查。mock 原圖以內容 hash 套用 75% 額外拒絕規則，live client 不使用該規則。
- **保存／設定**：`CACHE_TTL_HOURS` 最多 24 小時，新增 `CLEANUP_INTERVAL_SECONDS`；啟動與無流量背景排程提前清理試穿結果，使用 SQLite secure_delete／WAL checkpoint。人物原圖不寫入應用資料表，頁面到期或撤回同意清除人物照片；停機、備份與上游界線寫入 README。
- **UI／翻譯**：新增英文選物首頁、商品頁、`/sell` 與 `/compare`，使用奶油白、墨綠、襯線標題；商品卡與詳情共用照片切換，單次與比較共用試穿元件。保留 390px／桌機版面、原生語意控制、同意鎖定、固定照片比例與狀態空間，補上圖示與跳至內容連結裁切。
- **素材／授權**：自行以 Pillow／固定紋理生成三件衣服與合成人偶；明確執行腳本才填入 demo，商品種子不含人物，README 標示程式來源與 CC0 1.0。
- **驗證**：pytest 98 項通過，ruff、mypy、前端 typecheck／lint／build 通過；1440／390px 以真實本機瀏覽器完成照片整理、刊登、同意、品質檢查、試穿與比較，保存 11 張截圖。前端錯誤／空資料 fixture 與後端測試分開記錄，沒有真實 Clothsy 或真人驗收。
- **版本／界線**：新增買家產品能力，前後端升至 0.2.0；僅本機提交，無 push、部署或真實 API 額度。完整證據見 `docs/phase2-verification.md`。
- **修改檔案**：
  - `.env.example`
  - `.gitignore`
  - `CHANGELOG.md`
  - `README.md`
  - `backend/app/clothsy/base.py`
  - `backend/app/clothsy/mock.py`
  - `backend/app/config.py`
  - `backend/app/demo.py`
  - `backend/app/listings.py`
  - `backend/app/main.py`
  - `backend/app/retention.py`
  - `backend/app/storage.py`
  - `backend/app/tryon_service.py`
  - `backend/pyproject.toml`
  - `backend/scripts/seed_demo.py`
  - `backend/tests/test_api.py`
  - `backend/tests/test_buyer_flow.py`
  - `docs/phase2-design.md`
  - `docs/phase2-verification.md`
  - `docs/screenshots/desktop-collection.png`
  - `docs/screenshots/desktop-compare.png`
  - `docs/screenshots/desktop-seller-published.png`
  - `docs/screenshots/desktop-tryon.png`
  - `docs/screenshots/mobile-collection.png`
  - `docs/screenshots/mobile-compare.png`
  - `docs/screenshots/mobile-empty.png`
  - `docs/screenshots/mobile-listing-removed.png`
  - `docs/screenshots/mobile-load-failed.png`
  - `docs/screenshots/mobile-seller-published.png`
  - `docs/screenshots/mobile-tryon.png`
  - `frontend/app/compare/page.tsx`
  - `frontend/app/globals.css`
  - `frontend/app/icon.svg`
  - `frontend/app/layout.tsx`
  - `frontend/app/page.tsx`
  - `frontend/app/products/[id]/page.tsx`
  - `frontend/app/sell/page.tsx`
  - `frontend/components/Collection.tsx`
  - `frontend/components/PhotoSwitch.tsx`
  - `frontend/components/ProductDetail.tsx`
  - `frontend/components/TryOnPanel.tsx`
  - `frontend/lib/api.ts`
  - `frontend/lib/messages.ts`
  - `frontend/next.config.ts`
  - `frontend/package-lock.json`
  - `frontend/package.json`
  - `frontend/public/demo/clay-original.jpg`
  - `frontend/public/demo/forest-original.jpg`
  - `frontend/public/demo/indigo-original.jpg`
  - `frontend/public/demo/synthetic-mannequin.jpg`

### 商品照片整理與本機 mock 骨架（0.1.0）

- **現象／功能目標**：賣家需要把背景雜亂的二手衣照片整理為白底商品照，並在送出試穿前取得重拍建議；原工作區僅有未提交的後端草稿。
- **技術細節**：沿用 FastAPI 草稿，修正遮罩縮放型別、50 MP 解碼限制、空前景報告缺欄位、缺腳照被允許送出，以及試穿端點未整理／檢查衣服的問題。回應模型移入 `schema.py`，額度讀取經過 service。
- **技術細節**：完成 rembg/u2net 去背、連通區域裁切、白底、長邊上限與 JPEG 壓縮；MediaPipe 使用 Pose Landmarker。保留 Clothsy mock／live 公開介面、上傳與非同步輪詢、穩定 Idempotency-Key、429／所有 5xx 退避重試與 422 重拍訊息，mock 成功圖改為純合成佔位圖，不保留上傳原圖。
- **資料庫**：SQLite `tryon_cache` 保存輸入 hash 與結果，`quota_usage` 保存 session／總額度保留與使用狀態，失敗退還本機額度，同程序同輸入以鎖協調。
- **UI／前端**：Next.js／TypeScript 賣家頁新增選檔、原圖／整理後對照、品質報告、下載、載入／錯誤／空背景狀態；切換照片取消舊請求，失敗保留原圖，繁中介面集中在訊息表，品質建議依規格維持英文。
- **設定**：提供兩份 `.env.example`，後端預設 mock；忽略 `graft/`、模型、資料庫、環境與建置產物，固定前端及已驗證後端依賴。
- **文件／驗證**：補齊安裝、啟動、合成圖片、第三方授權及驗證紀錄。pytest 76 項通過，ruff、mypy、前端 typecheck／lint／正式 build 通過；真實本機 rembg 與 MediaPipe 負例已執行，瀏覽器以合成圖片確認成功、重拍與失敗情境。
- **界線**：未呼叫真實 Clothsy、使用真人照片、push、部署或投稿；live 對帳、共用限流、跨程序協調與嚴格 24 小時清理仍待後續完成，詳見 README。
- **修改檔案**：
  - `.env.example`
  - `.gitignore`
  - `backend/app/__init__.py`
  - `backend/app/clothsy/__init__.py`
  - `backend/app/clothsy/base.py`
  - `backend/app/clothsy/live.py`
  - `backend/app/clothsy/mock.py`
  - `backend/app/config.py`
  - `backend/app/imaging/__init__.py`
  - `backend/app/imaging/background.py`
  - `backend/app/imaging/io.py`
  - `backend/app/imaging/person.py`
  - `backend/app/imaging/pipeline.py`
  - `backend/app/imaging/quality.py`
  - `backend/app/main.py`
  - `backend/app/schema.py`
  - `backend/app/storage.py`
  - `backend/app/tryon_service.py`
  - `backend/pyproject.toml`
  - `backend/requirements.txt`
  - `backend/requirements-dev.txt`
  - `backend/requirements-lock.txt`
  - `backend/scripts/download_models.py`
  - `backend/scripts/make_demo.py`
  - `backend/tests/__init__.py`
  - `backend/tests/conftest.py`
  - `backend/tests/test_api.py`
  - `backend/tests/test_garment_pipeline.py`
  - `backend/tests/test_live_client.py`
  - `backend/tests/test_person_check.py`
  - `backend/tests/test_storage.py`
  - `backend/tests/test_tryon_service.py`
  - `CHANGELOG.md`
  - `docs/verification.md`
  - `frontend/.env.example`
  - `frontend/app/globals.css`
  - `frontend/app/layout.tsx`
  - `frontend/app/page.tsx`
  - `frontend/eslint.config.mjs`
  - `frontend/lib/garment.ts`
  - `frontend/lib/messages.ts`
  - `frontend/next.config.ts`
  - `frontend/next-env.d.ts`
  - `frontend/package.json`
  - `frontend/package-lock.json`
  - `frontend/tsconfig.json`
  - `README.md`
