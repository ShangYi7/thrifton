"""Live Clothsy client：非同步試穿、退避與保守的本機額度對帳。"""

from __future__ import annotations

import asyncio
import hashlib
import random
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from urllib.parse import quote

import httpx
from pydantic import JsonValue, TypeAdapter, ValidationError

from app.clothsy.base import (
    ClothsyAuthError,
    ClothsyError,
    ClothsyTimeoutError,
    ClothsyUnavailableError,
    ClothsyValidationError,
    PhotoRejectedError,
    RateLimitedError,
    Sleep,
    TryonJob,
    TryonRequest,
    TryonStatus,
    photo_rejected,
)
from app.config import Settings
from app.live_quota import LiveQuotaLedger

RETRYABLE_STATUS = {429, *range(500, 600)}
JSON_OBJECT = TypeAdapter(dict[str, JsonValue])
BACKOFF_BASE_SECONDS = 1.0
BACKOFF_CAP_SECONDS = 20.0

_STATUS_ALIASES: dict[str, TryonStatus] = {
    "queued": "queued",
    "pending": "queued",
    "processing": "processing",
    "running": "processing",
    "in_progress": "processing",
    "succeeded": "succeeded",
    "completed": "succeeded",
    "success": "succeeded",
    "failed": "failed",
    "error": "failed",
}


class LiveClothsyClient:
    """真正呼叫 Clothsy 的 client。

    - 每個 POST 都帶 Idempotency-Key，重試時沿用同一把 key，不會重複扣額度。
    - 429 / 5xx / 網路錯誤用指數退避加 jitter 重試，尊重 Retry-After。
    - 401/403 不重試，訊息不帶任何 key 內容。
    """

    def __init__(
        self,
        api_key: str,
        base_url: str,
        *,
        timeout: float = 75.0,
        max_retries: int = 4,
        transport: httpx.AsyncBaseTransport | None = None,
        sleep: Sleep = asyncio.sleep,
        ledger: LiveQuotaLedger | None = None,
    ) -> None:
        if timeout < 70:
            raise ValueError("Live client timeout must be at least 70 seconds")
        if ledger is None:
            settings = Settings()
            ledger = LiveQuotaLedger(settings.live_credit_db_path, settings.live_credit_hard_cap)
        self.ledger = ledger
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers={"Authorization": f"Bearer {api_key}", "Accept": "application/json"},
            timeout=httpx.Timeout(timeout, connect=10.0),
            transport=transport,
        )
        self._max_retries = max_retries
        self._sleep = sleep

    async def upload_image(self, data: bytes, content_type: str) -> str:
        if len(data) > 4 * 1024 * 1024:
            raise ClothsyValidationError("Image must be no larger than 4 MB.", code="IMAGE_TOO_LARGE")
        if content_type not in ("image/jpeg", "image/png"):
            raise ClothsyValidationError("Only JPEG and PNG images are accepted.", code="UNSUPPORTED_MEDIA_TYPE")
        ext = "jpg" if content_type == "image/jpeg" else "png"
        # 上傳的 key 由內容 hash 產生：同一張圖重送不會變成兩份
        key = "upload-" + hashlib.sha256(data).hexdigest()[:40]
        body = await self._request(
            "POST", "/images", idempotency_key=key, files={"file": (f"image.{ext}", data, content_type)}
        )
        nested = body.get("data")
        image_id = body.get("id") or body.get("imageId") or (nested.get("id") if isinstance(nested, dict) else None)
        if not isinstance(image_id, str):
            raise ClothsyError("Unexpected response from the try-on service.", code="BAD_UPSTREAM_RESPONSE")
        return image_id

    async def create_tryon(self, request: TryonRequest, idempotency_key: str) -> TryonJob:
        payload: dict[str, JsonValue] = {
            "personImageId": request.person_image_id,
            "garmentImageId": request.garment_image_id,
            "consent": True,
        }
        if request.title:
            payload["title"] = request.title
        # NOTE: 已知工作只讀取；沒有 id 的不明支出不得跨請求重建，以免冪等期限後再次扣款。
        known_job = self.ledger.job_for(idempotency_key)
        if known_job is not None:
            return await self.get_tryon(known_job)
        if not self.ledger.reserve(idempotency_key):
            raise ClothsyUnavailableError("A previous request is unresolved. Contact the site owner to reconcile it.")
        try:
            body = await self._request("POST", "/tryons", idempotency_key=idempotency_key, json=payload)
        except (ClothsyAuthError, ClothsyValidationError, PhotoRejectedError):
            self.ledger.reject(idempotency_key)
            raise
        job = _parse_job(body)
        self.ledger.observe(idempotency_key, job.id, job.status)
        return job

    async def get_tryon(self, job_id: str) -> TryonJob:
        body = await self._request("GET", f"/tryons/{quote(job_id, safe='')}")
        job = _parse_job(body)
        self.ledger.observe(None, job.id, job.status)
        return job

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _request(
        self,
        method: str,
        path: str,
        *,
        idempotency_key: str | None = None,
        json: dict[str, JsonValue] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
    ) -> dict[str, JsonValue]:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
        last_exc: ClothsyError | None = None
        for attempt in range(self._max_retries + 1):
            try:
                resp = await self._client.request(method, path, headers=headers, json=json, files=files)
            except httpx.TimeoutException:
                last_exc = ClothsyTimeoutError("The try-on service timed out. Please try again.")
                retry_after = None
            except httpx.TransportError:
                last_exc = ClothsyUnavailableError("Couldn't reach the try-on service. Please try again shortly.")
                retry_after = None
            else:
                if resp.status_code < 400:
                    return _json_or_empty(resp)
                if resp.status_code not in RETRYABLE_STATUS:
                    raise _map_error(resp)
                last_exc = _map_error(resp)
                retry_after = _retry_after_seconds(resp)

            if attempt < self._max_retries:
                await self._sleep(_backoff_delay(attempt, retry_after))
        assert last_exc is not None
        raise last_exc


def _backoff_delay(attempt: int, retry_after: float | None) -> float:
    """指數退避：1, 2, 4, 8… 秒加上最多 25% jitter，上限 20 秒；伺服器給的 Retry-After 優先。"""
    if retry_after is not None:
        delay: float = min(BACKOFF_BASE_SECONDS * (2**attempt), BACKOFF_CAP_SECONDS)
        return max(retry_after, delay)
    base: float = min(BACKOFF_BASE_SECONDS * (2**attempt), BACKOFF_CAP_SECONDS)
    return base + random.uniform(0, base * 0.25)


def _retry_after_seconds(resp: httpx.Response) -> float | None:
    raw = resp.headers.get("Retry-After")
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except ValueError:
        try:
            deadline = parsedate_to_datetime(raw)
            if deadline.tzinfo is None:
                deadline = deadline.replace(tzinfo=UTC)
            return max(0.0, (deadline - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return None


def _json_or_empty(resp: httpx.Response) -> dict[str, JsonValue]:
    try:
        return JSON_OBJECT.validate_json(resp.content)
    except ValidationError:
        return {}


def _error_fields(body: dict[str, JsonValue]) -> tuple[str, str | None]:
    err = body.get("error")
    if isinstance(err, dict):
        message = err.get("message")
        return str(err.get("code") or ""), message if isinstance(message, str) else None
    message = body.get("message")
    return str(body.get("code") or (err if isinstance(err, str) else "")), message if isinstance(message, str) else None


def _map_error(resp: httpx.Response) -> ClothsyError:
    body = _json_or_empty(resp)
    code, message = _error_fields(body)
    status = resp.status_code
    if status in (401, 403):
        return ClothsyAuthError("The try-on service rejected our credentials. Please contact the site owner.")
    if status == 422:
        return photo_rejected(code, message)
    if status == 429:
        return RateLimitedError("Too many try-ons right now. Please wait a minute and try again.")
    if status >= 500:
        return ClothsyUnavailableError("The try-on service is temporarily unavailable. Please try again shortly.")
    return ClothsyValidationError(message or "The try-on request was invalid.", code=code or f"HTTP_{status}")


def _parse_job(body: dict[str, JsonValue]) -> TryonJob:
    data = body.get("data") if isinstance(body.get("data"), dict) else body
    assert isinstance(data, dict)
    job_id = data.get("id") or data.get("tryonId")
    raw_status = str(data.get("status") or "").lower()
    status = _STATUS_ALIASES.get(raw_status)
    if not isinstance(job_id, str) or status is None:
        raise ClothsyError("Unexpected response from the try-on service.", code="BAD_UPSTREAM_RESPONSE")
    result_url = data.get("resultImageUrl") or data.get("resultUrl") or data.get("outputUrl")
    code, message = _error_fields(data)
    return TryonJob(
        id=job_id,
        status=status,
        result_url=result_url if isinstance(result_url, str) else None,
        error_code=code or None,
        error_message=message if isinstance(message, str) else None,
    )
