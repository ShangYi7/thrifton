"""試穿業務邏輯：快取 → 額度 → 上傳 → 建立並輪詢 → 寫回快取。"""

from __future__ import annotations

import asyncio
import hashlib
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from app.clothsy import (
    TITLE_MAX_LENGTH,
    ClothsyClient,
    ClothsyValidationError,
    TryonRequest,
    run_tryon,
)
from app.storage import (
    CachedTryon,
    QuotaLedger,
    QuotaStatus,
    TryonCache,
    compute_cache_key,
    idempotency_key_for,
)


@dataclass(frozen=True)
class TryonOutcome:
    job_id: str
    result_url: str | None
    result_image: bytes | None
    content_type: str | None
    latency_ms: int
    cached: bool


class TryonService:
    """把快取、額度和 Clothsy client 串起來。

    同一組輸入同時進來時用 per-key lock 排隊，第二個請求會直接命中第一個寫入的快取，
    不會重複扣額度。
    """

    def __init__(
        self,
        client: ClothsyClient,
        cache: TryonCache,
        quota: QuotaLedger,
        *,
        poll_interval: float = 2.5,
        max_wait: float = 180.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._client = client
        self._cache = cache
        self._quota = quota
        self._poll_interval = poll_interval
        self._max_wait = max_wait
        self._clock = clock
        # key -> (lock, 正在使用或等待的請求數)；計數歸零才移除，避免 dict 無限長大
        self._locks: dict[str, tuple[asyncio.Lock, int]] = {}

    def quota_status(self, session_id: str) -> QuotaStatus:
        """提供目前 session 的額度，API 不直接存取儲存層。"""
        return self._quota.status(session_id)

    async def try_on(
        self,
        *,
        session_id: str,
        person_image: bytes,
        person_content_type: str,
        garment_image: bytes,
        garment_content_type: str,
        title: str | None,
        source_variant: Literal["original", "cleaned"] = "cleaned",
    ) -> TryonOutcome:
        """執行一次試穿（或回傳快取）。

        Raises:
            QuotaExceededError: 額度用完（快取命中時不檢查額度）。
            ClothsyError: 上游錯誤，額度已退回。
        """
        title = (title or "").strip() or None
        if title is not None and len(title) > TITLE_MAX_LENGTH:
            raise ClothsyValidationError(f"Title must be at most {TITLE_MAX_LENGTH} characters.", code="TITLE_TOO_LONG")

        key = compute_cache_key(person_image, garment_image, title)
        # NOTE: 即使兩版照片剛好編碼相同，也不能讓比較中的 mock 原圖規則被整理圖快取繞過。
        key = hashlib.sha256(f"{source_variant}:{key}".encode("ascii")).hexdigest()
        lock, users = self._locks.get(key, (asyncio.Lock(), 0))
        self._locks[key] = (lock, users + 1)
        try:
            async with lock:
                hit = self._cache.get(key)
                if hit is not None:
                    return _outcome(hit, cached=True)

                reservation = self._quota.reserve(session_id, key)
                try:
                    person_id = await self._client.upload_image(person_image, person_content_type)
                    garment_id = await self._client.upload_image(garment_image, garment_content_type)
                    result = await run_tryon(
                        self._client,
                        TryonRequest(person_id, garment_id, title, source_variant),
                        idempotency_key_for(key),
                        poll_interval=self._poll_interval,
                        max_wait=self._max_wait,
                    )
                except BaseException:
                    self._quota.release(reservation)
                    raise
                self._quota.commit(reservation)

                entry = CachedTryon(
                    job_id=result.job_id,
                    result_url=result.result_url,
                    result_image=result.result_image,
                    content_type=result.result_content_type,
                    latency_ms=result.latency_ms,
                    created_at=self._clock(),
                )
                self._cache.put(key, entry)
                return _outcome(entry, cached=False)
        finally:
            _, remaining = self._locks[key]
            if remaining <= 1:
                del self._locks[key]
            else:
                self._locks[key] = (lock, remaining - 1)


def _outcome(entry: CachedTryon, *, cached: bool) -> TryonOutcome:
    return TryonOutcome(
        job_id=entry.job_id,
        result_url=entry.result_url,
        result_image=entry.result_image,
        content_type=entry.content_type,
        latency_ms=entry.latency_ms,
        cached=cached,
    )
