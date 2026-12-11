"""Clothsy 試穿 client 的公開入口。用 CLOTHSY_MODE=mock|live 切換實作。"""

from app.clothsy.base import (
    TITLE_MAX_LENGTH,
    ClothsyAuthError,
    ClothsyClient,
    ClothsyError,
    ClothsyTimeoutError,
    ClothsyUnavailableError,
    ClothsyValidationError,
    PhotoRejectedError,
    RateLimitedError,
    TryonFailedError,
    TryonJob,
    TryonRequest,
    TryonResult,
    run_tryon,
)
from app.clothsy.live import LiveClothsyClient
from app.clothsy.mock import MockClothsyClient, MockScenario
from app.config import Settings
from app.live_quota import LiveQuotaLedger


def build_client(settings: Settings) -> ClothsyClient:
    """依設定建立 client。live 模式缺 key 會在 Settings 驗證時就失敗。"""
    if settings.clothsy_mode == "live":
        assert settings.clothsy_api_key is not None
        return LiveClothsyClient(
            settings.clothsy_api_key.get_secret_value(),
            settings.clothsy_base_url,
            timeout=settings.clothsy_timeout_seconds,
            max_retries=settings.clothsy_max_retries,
            ledger=LiveQuotaLedger(settings.live_credit_db_path, settings.live_credit_hard_cap),
        )
    return MockClothsyClient(settings.clothsy_mock_scenario)


__all__ = [
    "TITLE_MAX_LENGTH",
    "ClothsyAuthError",
    "ClothsyClient",
    "ClothsyError",
    "ClothsyTimeoutError",
    "ClothsyUnavailableError",
    "ClothsyValidationError",
    "LiveClothsyClient",
    "MockClothsyClient",
    "MockScenario",
    "PhotoRejectedError",
    "RateLimitedError",
    "TryonFailedError",
    "TryonJob",
    "TryonRequest",
    "TryonResult",
    "build_client",
    "run_tryon",
]
