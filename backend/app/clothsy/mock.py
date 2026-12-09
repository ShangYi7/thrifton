"""Mock Clothsy client：開發與測試用，不連網、不花額度，可模擬各種失敗情境。"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass
from enum import StrEnum

from PIL import Image, ImageDraw

from app.clothsy.base import (
    ClothsyUnavailableError,
    ClothsyValidationError,
    RateLimitedError,
    TryonJob,
    TryonRequest,
    photo_rejected,
)


class MockScenario(StrEnum):
    SUCCESS = "success"
    PERSON_REJECTED = "person_rejected"
    GARMENT_REJECTED = "garment_rejected"
    FAILED = "failed"
    RATE_LIMITED = "rate_limited"
    SERVER_ERROR = "server_error"
    TIMEOUT = "timeout"


@dataclass
class _MockJob:
    request: TryonRequest
    polls: int = 0


class MockClothsyClient:
    """模擬 Clothsy 非同步試穿流程。

    - 相同 Idempotency-Key 回傳同一個工作（和真 API 行為一致）。
    - 成功時先回 processing 一次再回 succeeded，讓前端的進度顯示有機會跑到。
    - create_calls 計數讓測試確認快取真的擋下了呼叫。
    """

    def __init__(self, scenario: MockScenario | str = MockScenario.SUCCESS, processing_polls: int = 1) -> None:
        self.scenario = MockScenario(scenario)
        self.processing_polls = processing_polls
        self.create_calls = 0
        self.upload_calls = 0
        # NOTE: mock 只記錄不含影像的識別碼，避免開發程序長期保留人物原圖。
        self._images: set[str] = set()
        self._jobs: dict[str, _MockJob] = {}
        self._by_key: dict[str, str] = {}

    async def upload_image(self, data: bytes, content_type: str) -> str:
        if content_type not in ("image/jpeg", "image/png"):
            raise ClothsyValidationError("Only JPEG and PNG images are accepted.", code="UNSUPPORTED_MEDIA_TYPE")
        self.upload_calls += 1
        image_id = "img_mock_" + hashlib.sha256(data).hexdigest()[:16]
        self._images.add(image_id)
        return image_id

    async def create_tryon(self, request: TryonRequest, idempotency_key: str) -> TryonJob:
        if idempotency_key in self._by_key:
            return self._snapshot(self._by_key[idempotency_key])

        self.create_calls += 1
        if self.scenario is MockScenario.RATE_LIMITED:
            raise RateLimitedError("Too many try-ons right now. Please wait a minute and try again.")
        if self.scenario is MockScenario.SERVER_ERROR:
            raise ClothsyUnavailableError("The try-on service is temporarily unavailable. Please try again shortly.")
        if self.scenario is MockScenario.PERSON_REJECTED:
            raise photo_rejected("PERSON_PHOTO_REJECTED")
        if self.scenario is MockScenario.GARMENT_REJECTED:
            raise photo_rejected("GARMENT_REJECTED")
        # NOTE: 這是固定的示範分布（原圖 75% 被拒、整理圖 0%），不是產品準確率。
        # 分布由內容識別碼決定，重試不會靠抽籤得到不同結論；live client 忽略這個 mock 標記。
        if request.source_variant == "original" and int(request.garment_image_id[-8:], 16) % 4 != 0:
            raise photo_rejected("GARMENT_REJECTED")
        for image_id in (request.person_image_id, request.garment_image_id):
            if image_id not in self._images:
                raise ClothsyValidationError("Image not found or expired. Please upload again.", code="IMAGE_NOT_FOUND")

        job_id = "tryon_mock_" + hashlib.sha256(idempotency_key.encode()).hexdigest()[:16]
        self._jobs[job_id] = _MockJob(request=request)
        self._by_key[idempotency_key] = job_id
        return TryonJob(id=job_id, status="queued")

    async def get_tryon(self, job_id: str) -> TryonJob:
        if job_id not in self._jobs:
            raise ClothsyValidationError("Try-on not found.", code="TRYON_NOT_FOUND")
        self._jobs[job_id].polls += 1
        return self._snapshot(job_id)

    def _snapshot(self, job_id: str) -> TryonJob:
        job = self._jobs[job_id]
        polls = job.polls
        if polls == 0:
            return TryonJob(id=job_id, status="queued")
        if self.scenario is MockScenario.TIMEOUT or polls <= self.processing_polls:
            return TryonJob(id=job_id, status="processing")
        if self.scenario is MockScenario.FAILED:
            return TryonJob(
                id=job_id,
                status="failed",
                error_code="GENERATION_FAILED",
                error_message="The try-on could not be generated. No credit was used. Please try again.",
            )
        return TryonJob(id=job_id, status="succeeded", result_image=self._render(job.request))

    def _render(self, request: TryonRequest) -> bytes:
        """回傳明確標示 MOCK 的幾何佔位圖，不模擬真實試穿品質。"""
        person = Image.new("RGB", (800, 1000), "white")
        draw = ImageDraw.Draw(person)
        draw.ellipse((320, 100, 480, 260), fill=(200, 200, 200))
        draw.polygon(
            [
                (300, 280),
                (500, 280),
                (600, 400),
                (530, 450),
                (500, 400),
                (500, 650),
                (300, 650),
                (300, 400),
                (270, 450),
                (200, 400),
            ],
            fill=(80, 100, 150),
        )
        draw.rectangle((320, 660, 390, 900), fill=(150, 150, 150))
        draw.rectangle((410, 660, 480, 900), fill=(150, 150, 150))
        draw.text((20, 20), "MOCK TRY-ON - SYNTHETIC PLACEHOLDER", fill=(180, 20, 60))
        buf = io.BytesIO()
        person.save(buf, format="JPEG", quality=85)
        return buf.getvalue()

    async def aclose(self) -> None:
        self._images.clear()
        self._jobs.clear()
        self._by_key.clear()
