"""Clothsy client 共用型別、錯誤與輪詢邏輯（mock 與 live 共用同一套）。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Literal, Protocol

TryonStatus = Literal["queued", "processing", "succeeded", "failed"]

TITLE_MAX_LENGTH = 120


@dataclass(frozen=True)
class TryonRequest:
    person_image_id: str
    garment_image_id: str
    title: str | None = None
    source_variant: Literal["original", "cleaned"] = "original"


@dataclass(frozen=True)
class TryonJob:
    id: str
    status: TryonStatus
    result_url: str | None = None
    # mock 模式直接回傳圖片位元組；live 模式回傳 URL
    result_image: bytes | None = None
    error_code: str | None = None
    error_message: str | None = None


@dataclass(frozen=True)
class TryonResult:
    job_id: str
    result_url: str | None
    result_image: bytes | None
    result_content_type: str | None
    latency_ms: int


class ClothsyError(Exception):
    """Clothsy 呼叫失敗的基底類別。

    Attributes:
        code: 機器可讀的錯誤碼。
        user_message: 可以直接顯示給使用者的英文訊息。
        http_status: 我們的 API 應該回給前端的 HTTP 狀態碼。
    """

    code = "CLOTHSY_ERROR"
    http_status = 502

    def __init__(self, user_message: str, *, code: str | None = None) -> None:
        super().__init__(user_message)
        self.user_message = user_message
        if code is not None:
            self.code = code


class PhotoRejectedError(ClothsyError):
    """422 PERSON_PHOTO_REJECTED / GARMENT_REJECTED。"""

    http_status = 422


class ClothsyValidationError(ClothsyError):
    """其他 4xx 請求錯誤（欄位不對、圖片 id 過期等）。"""

    code = "INVALID_REQUEST"
    http_status = 400


class ClothsyAuthError(ClothsyError):
    """401/403：API key 錯誤或沒有權限。訊息不能洩漏 key。"""

    code = "AUTH_FAILED"
    http_status = 502


class RateLimitedError(ClothsyError):
    code = "RATE_LIMITED"
    http_status = 429


class ClothsyUnavailableError(ClothsyError):
    code = "UPSTREAM_UNAVAILABLE"
    http_status = 503


class ClothsyTimeoutError(ClothsyError):
    code = "TIMEOUT"
    http_status = 504


class TryonFailedError(ClothsyError):
    """試穿工作回 status=failed。Clothsy 會退還額度。"""

    code = "TRYON_FAILED"
    http_status = 502


PERSON_REJECTED_MESSAGE = (
    "Your photo was rejected. Use a clear, front-facing, full-body photo of one adult against a plain background."
)
GARMENT_REJECTED_MESSAGE = (
    "The garment photo was rejected. Use a photo with a single garment on a plain background, fully in frame."
)


def photo_rejected(code: str, detail: str | None = None) -> ClothsyError:
    """把 Clothsy 的 422 錯誤碼對應成清楚的使用者訊息。"""
    if code == "PERSON_PHOTO_REJECTED":
        return PhotoRejectedError(PERSON_REJECTED_MESSAGE, code=code)
    if code == "GARMENT_REJECTED":
        return PhotoRejectedError(GARMENT_REJECTED_MESSAGE, code=code)
    if code == "IMAGE_REJECTED":
        return PhotoRejectedError("This image cannot be used for a try-on. Please choose a different image.", code=code)
    msg = "The try-on request was invalid."
    if detail:
        msg = f"{msg} {detail}"
    return ClothsyValidationError(msg, code=code or "INVALID_REQUEST")


class ClothsyClient(Protocol):
    """Clothsy API 的最小介面。"""

    async def upload_image(self, data: bytes, content_type: str) -> str:
        """上傳圖片，回傳 img_… id（24 小時有效）。"""
        ...

    async def create_tryon(self, request: TryonRequest, idempotency_key: str) -> TryonJob:
        """建立非同步試穿工作（202）。"""
        ...

    async def get_tryon(self, job_id: str) -> TryonJob:
        """查詢試穿工作狀態。"""
        ...

    async def aclose(self) -> None: ...


Sleep = Callable[[float], Awaitable[None]]
Clock = Callable[[], float]


async def run_tryon(
    client: ClothsyClient,
    request: TryonRequest,
    idempotency_key: str,
    *,
    poll_interval: float = 2.5,
    max_wait: float = 180.0,
    sleep: Sleep = asyncio.sleep,
    clock: Clock = time.monotonic,
) -> TryonResult:
    """建立試穿並輪詢直到完成。

    Raises:
        TryonFailedError: 工作失敗（額度已退還）。
        ClothsyTimeoutError: 超過 max_wait 仍未完成。
        ClothsyError: 其他上游錯誤。
    """
    if request.title is not None and len(request.title) > TITLE_MAX_LENGTH:
        raise ClothsyValidationError(f"Title must be at most {TITLE_MAX_LENGTH} characters.", code="TITLE_TOO_LONG")

    started = clock()
    job = await client.create_tryon(request, idempotency_key)
    while True:
        if job.status == "succeeded":
            return TryonResult(
                job_id=job.id,
                result_url=job.result_url,
                result_image=job.result_image,
                result_content_type="image/jpeg" if job.result_image else None,
                latency_ms=round((clock() - started) * 1000),
            )
        if job.status == "failed":
            raise TryonFailedError(
                job.error_message or "The try-on could not be generated. No credit was used. Please try again.",
                code=job.error_code or "TRYON_FAILED",
            )
        if clock() - started >= max_wait:
            raise ClothsyTimeoutError("The try-on is taking too long. Please try again in a minute.")
        await sleep(poll_interval)
        job = await client.get_tryon(job.id)
