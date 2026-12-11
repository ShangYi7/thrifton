#!/usr/bin/env bash
set -euo pipefail

# Space 重啟時 /tmp 會清空；每次啟動自動建立可寫資料目錄
mkdir -p /tmp/thrifton-data

export DB_PATH="${DB_PATH:-/tmp/thrifton-data/thrifton.db}"
export LIVE_CREDIT_DB_PATH="${LIVE_CREDIT_DB_PATH:-/tmp/thrifton-data/live-credits.db}"
export REMBG_HOME="${REMBG_HOME:-/app/models}"
export POSE_MODEL_PATH="${POSE_MODEL_PATH:-/app/backend/models/pose_landmarker_lite.task}"
export AUTO_SEED_DEMO="${AUTO_SEED_DEMO:-true}"
export BACKEND_URL="${BACKEND_URL:-http://127.0.0.1:8000}"
export CORS_ORIGINS="${CORS_ORIGINS:-[\"http://localhost:7860\",\"http://127.0.0.1:7860\",\"http://localhost:3000\",\"http://127.0.0.1:3000\"]}"

# 若映像內含離線展示素材且未手動覆寫 SHOWCASE_DIR，自動啟用
if [ -z "${SHOWCASE_DIR:-}" ] && [ -f /app/showcase-data/manifest.json ]; then
  export SHOWCASE_DIR=/app/showcase-data
fi

# Hugging Face Spaces（HTTPS + iframe 內嵌）預設啟用 Secure + SameSite=None cookie
if [ -n "${SPACE_HOST:-}" ]; then
  export SESSION_COOKIE_SECURE="${SESSION_COOKIE_SECURE:-true}"
  export SESSION_COOKIE_SAMESITE="${SESSION_COOKIE_SAMESITE:-none}"
fi

# 防呆提示：live 模式缺 key 時清楚印出設定位置（不輸出任何機密值）
if [ "${CLOTHSY_MODE:-mock}" = "live" ] && [ -z "${CLOTHSY_API_KEY:-}" ]; then
  echo "ERROR: CLOTHSY_MODE=live requires CLOTHSY_API_KEY to be configured as a Space Secret." >&2
  echo "Set it under Space Settings -> Variables and secrets -> New secret -> CLOTHSY_API_KEY." >&2
  exit 1
fi

# 單一 uvicorn worker（依專案架構約定，確保 SQLite 帳本與 per-key lock 行為一致）
(
  cd /app/backend
  exec uvicorn app.main:app_factory --factory --host 127.0.0.1 --port 8000 --workers 1
) &
BACKEND_PID=$!

cleanup() {
  kill "${FRONTEND_PID:-}" "${BACKEND_PID:-}" 2>/dev/null || true
}
trap cleanup SIGTERM SIGINT EXIT

# 等待後端健康檢查就緒（最多 60 秒）
READY=0
for _ in $(seq 1 60); do
  if ! kill -0 "$BACKEND_PID" 2>/dev/null; then
    echo "ERROR: Backend exited before becoming ready." >&2
    wait "$BACKEND_PID"
    exit 1
  fi
  if curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then
    READY=1
    break
  fi
  sleep 1
done

if [ "$READY" -ne 1 ]; then
  echo "ERROR: Backend health check timed out after 60s." >&2
  exit 1
fi

# 啟動 Next.js standalone 前端監聽 Space 預設埠 7860
(
  cd /app/frontend
  exec node server.js
) &
FRONTEND_PID=$!

# 監看兩個程序，任一異常結束即退出讓容器平台重啟
wait -n "$BACKEND_PID" "$FRONTEND_PID"
