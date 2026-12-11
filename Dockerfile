# Stage 1: 建置 Next.js standalone 前端
FROM node:22-slim AS frontend-builder

WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci

COPY frontend/ ./
ENV NEXT_TELEMETRY_DISABLED=1
ENV NEXT_OUTPUT_STANDALONE=true
ENV BACKEND_URL=http://127.0.0.1:8000
RUN npm run build

# Stage 2: 單一執行映像（FastAPI + Next.js on port 7860，適用 Hugging Face Spaces 免費 CPU）
FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=7860 \
    HOSTNAME=0.0.0.0 \
    BACKEND_URL=http://127.0.0.1:8000 \
    REMBG_HOME=/app/models \
    POSE_MODEL_PATH=/app/backend/models/pose_landmarker_lite.task \
    DB_PATH=/tmp/thrifton-data/thrifton.db \
    LIVE_CREDIT_DB_PATH=/tmp/thrifton-data/live-credits.db \
    AUTO_SEED_DEMO=true

# OpenCV / MediaPipe 與健康檢查所需最小系統函式庫
RUN apt-get update && apt-get install -y --no-install-recommends \
    libgl1 \
    libglib2.0-0 \
    libgomp1 \
    curl \
    ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# 直接複製 Node.js 執行檔以啟動 Next.js standalone server，不額外安裝 apt nodejs
COPY --from=frontend-builder /usr/local/bin/node /usr/local/bin/node

# 建立非 root 使用者（Hugging Face Spaces 建議 UID 1000）
RUN useradd -m -u 1000 user

WORKDIR /app

# 先安裝後端套件以利 Docker layer cache
COPY backend/requirements.txt /app/backend/requirements.txt
RUN pip install --no-cache-dir -r /app/backend/requirements.txt

# 複製後端原始碼與模型下載腳本
COPY backend/app /app/backend/app
COPY backend/scripts /app/backend/scripts

# Build 時預先下載 MediaPipe Pose Landmarker（Apache-2.0, ~6 MB）與 rembg u2net（Apache-2.0, ~176 MB）
RUN mkdir -p /app/models /app/backend/models \
    && python /app/backend/scripts/download_models.py \
    && REMBG_HOME=/app/models python -c "from rembg import new_session; new_session('u2net')"

# 複製 Next.js standalone 輸出與靜態資源
COPY --from=frontend-builder /app/frontend/.next/standalone /app/frontend
COPY --from=frontend-builder /app/frontend/.next/static /app/frontend/.next/static
COPY --from=frontend-builder /app/frontend/public /app/frontend/public

# 選配離線展示資料（GitHub repo 僅含 .gitkeep；HF Space 部署時含精選 Pexels + AI 虛構人物展示素材）
COPY showcase-data /app/showcase-data

# 複製啟動腳本並確保 Unix 換行與可執行權限
COPY docker/start.sh /app/docker/start.sh
RUN sed -i 's/\r$//' /app/docker/start.sh \
    && chmod +x /app/docker/start.sh \
    && chown -R user:user /app

USER user

EXPOSE 7860

CMD ["/app/docker/start.sh"]
