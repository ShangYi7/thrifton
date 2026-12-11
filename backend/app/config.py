"""後端設定：全部從環境變數讀取（營運方決定，不開放給終端使用者）。"""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.imaging.background import GarmentEngine

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    """ThriftOn 後端設定。

    API key 只從 `CLOTHSY_API_KEY` 環境變數讀進來，用 SecretStr 包住避免被 log 或 repr 印出。
    """

    model_config = SettingsConfigDict(env_file=PROJECT_ROOT / ".env", env_file_encoding="utf-8", extra="ignore")

    # Clothsy 試穿 API
    clothsy_mode: Literal["mock", "live"] = "mock"
    clothsy_api_key: SecretStr | None = None
    clothsy_base_url: str = "https://api.clothsyai.fabricvton.com/api/v1"
    # mock 模式要模擬的情境，見 app.clothsy.mock.MockScenario
    clothsy_mock_scenario: str = "success"
    # 官方 sync 端點最多等 ~55 秒，client timeout 要更長
    clothsy_timeout_seconds: float = Field(default=75.0, ge=70)
    clothsy_poll_interval_seconds: float = Field(default=2.5, gt=0, le=3)
    clothsy_max_wait_seconds: float = Field(default=180.0, gt=0)
    clothsy_max_retries: int = Field(default=4, ge=0, le=10)

    # 額度保護（每隊只有 100 次，評審試玩另外限制每個 session）
    quota_total: int = Field(default=30, ge=0)
    quota_per_session: int = Field(default=3, ge=0)
    live_credit_hard_cap: int = Field(default=6, ge=0)
    live_credit_db_path: str = str(PROJECT_ROOT / "data" / "live-credits.db")

    # 儲存
    db_path: str = "data/thrifton.db"
    # 試穿結果含有使用者的樣貌，依隱私承諾 24 小時內刪除
    cache_ttl_hours: float = Field(default=24.0, gt=0, le=24)
    cleanup_interval_seconds: float = Field(default=60.0, ge=0.01, le=300)

    # 上傳限制（防止吃爆記憶體）
    max_upload_mb: float = Field(default=15.0, gt=0, le=50)

    # 去背引擎：u2net（正式，Apache-2.0 權重）或 threshold（純色背景的開發／測試用替代品，不需下載模型）
    garment_remover: GarmentEngine = "u2net"
    # rembg 模型目錄（每個模型約 170MB）；未設定時用 rembg 預設的使用者目錄
    rembg_home: str | None = None
    # 離線唯讀展示資料夾（scripts/build_showcase.py 產生，放在 repo 外）；未設定時 /compare 顯示未設定
    showcase_dir: str | None = None
    # MediaPipe Pose Landmarker 模型檔路徑（.task）
    pose_model_path: str = "models/pose_landmarker_lite.task"

    cors_origins: list[str] = ["http://localhost:3000", "http://127.0.0.1:3000"]
    # 本機 http 開發時關掉 Secure cookie；正式環境一定要 true
    session_cookie_secure: bool = False
    # 內嵌在 Hugging Face Spaces iframe（HTTPS）時需設 none + secure=true 才能穩定保存 session cookie
    session_cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    # 容器環境（如 HF Spaces ephemeral storage）啟動且資料庫為空時自動建立三件 CC0 示範刊登
    auto_seed_demo: bool = False

    @field_validator("garment_remover", mode="before")
    @classmethod
    def _legacy_remover_name(cls, value: object) -> object:
        # NOTE: 0.2 以前的 `.env` 寫 GARMENT_REMOVER=rembg 代表 u2net 去背。
        if value == "cloth_seg":
            # cloth_seg 權重授權未標示，不放進公開版本；明確拒絕，避免設定被默默換成別的引擎。
            raise ValueError("GARMENT_REMOVER=cloth_seg was removed: its model weights have no stated license.")
        return "u2net" if value == "rembg" else value

    @model_validator(mode="after")
    def _require_key_in_live_mode(self) -> Settings:
        if self.clothsy_mode == "live":
            if not self.clothsy_api_key or not self.clothsy_api_key.get_secret_value().strip():
                raise ValueError("CLOTHSY_MODE=live requires CLOTHSY_API_KEY to be set")
            if self.clothsy_poll_interval_seconds < 2:
                raise ValueError("Live polling interval must be between 2 and 3 seconds")
        if self.session_cookie_samesite == "none" and not self.session_cookie_secure:
            raise ValueError("SESSION_COOKIE_SAMESITE=none requires SESSION_COOKIE_SECURE=true")
        # NOTE: Hugging Face Spaces 會注入 SPACE_HOST（如 user-space.hf.space）；
        # 自動加入允許 Origin，避免同源代理 POST 被 403 擋下。
        space_host = os.environ.get("SPACE_HOST", "").strip()
        if space_host and re.fullmatch(r"[A-Za-z0-9.-]+", space_host):
            origin = f"https://{space_host}"
            if origin not in self.cors_origins:
                self.cors_origins = [*self.cors_origins, origin]
        # NOTE: 不因啟動目錄改變而切換帳本，否則同一上限可能被兩個資料庫分別計算。
        live_path = Path(self.live_credit_db_path)
        if not live_path.is_absolute():
            self.live_credit_db_path = str(PROJECT_ROOT / live_path)
        return self

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)


@lru_cache
def get_settings() -> Settings:
    """讀取並快取設定（整個 process 只建一次）。"""
    return Settings()
