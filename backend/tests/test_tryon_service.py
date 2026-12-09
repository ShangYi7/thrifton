"""試穿服務：快取命中、額度上限、mock client 的各種失敗情境。"""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from app.clothsy import (
    ClothsyError,
    ClothsyTimeoutError,
    ClothsyUnavailableError,
    ClothsyValidationError,
    MockClothsyClient,
    MockScenario,
    PhotoRejectedError,
    RateLimitedError,
    TryonFailedError,
    TryonRequest,
)
from app.imaging import prepare_photo_for_upload
from app.storage import Database, QuotaExceededError, QuotaLedger, TryonCache
from app.tryon_service import TryonOutcome, TryonService
from tests.conftest import make_garment_photo, make_plain_photo

PERSON = prepare_photo_for_upload(make_plain_photo())
GARMENT = prepare_photo_for_upload(make_garment_photo())


def _service(
    tmp_path: Path, scenario: MockScenario = MockScenario.SUCCESS, total: int = 10, per_session: int = 5
) -> tuple[TryonService, MockClothsyClient, QuotaLedger, TryonCache]:
    db = Database(str(tmp_path / "t.db"))
    client = MockClothsyClient(scenario)
    cache = TryonCache(db, ttl_seconds=3600)
    quota = QuotaLedger(db, total, per_session)
    svc = TryonService(client, cache, quota, poll_interval=0.001, max_wait=0.05)
    return svc, client, quota, cache


async def _run(
    svc: TryonService,
    session: str = "s1",
    title: str | None = "Blue tee",
    person: bytes = PERSON,
) -> TryonOutcome:
    return await svc.try_on(
        session_id=session,
        person_image=person,
        person_content_type="image/jpeg",
        garment_image=GARMENT,
        garment_content_type="image/jpeg",
        title=title,
    )


async def test_success_returns_image_and_uses_one_credit(tmp_path: Path) -> None:
    svc, client, quota, _ = _service(tmp_path)
    out = await _run(svc)
    assert not out.cached
    assert out.result_image and out.result_image[:2] == b"\xff\xd8"  # JPEG magic
    assert out.latency_ms >= 0
    assert client.create_calls == 1
    assert quota.status("s1").total_used == 1


async def test_cache_hit_skips_client_and_quota(tmp_path: Path) -> None:
    svc, client, quota, _ = _service(tmp_path)
    first = await _run(svc)
    second = await _run(svc, session="other-session")
    assert second.cached
    assert second.job_id == first.job_id
    assert second.result_image == first.result_image
    assert client.create_calls == 1
    assert quota.status("s1").total_used == 1


async def test_different_title_is_a_cache_miss(tmp_path: Path) -> None:
    svc, client, _, _ = _service(tmp_path)
    await _run(svc, title="Blue tee")
    out = await _run(svc, title="Blue tee, oversized")
    assert not out.cached
    assert client.create_calls == 2


async def test_cache_hit_still_works_when_quota_is_exhausted(tmp_path: Path) -> None:
    svc, _, _, _ = _service(tmp_path, total=1)
    await _run(svc)
    out = await _run(svc, session="s2")
    assert out.cached


async def test_session_limit_blocks_before_calling_client(tmp_path: Path) -> None:
    svc, client, _, _ = _service(tmp_path, per_session=1)
    await _run(svc, title="a")
    with pytest.raises(QuotaExceededError) as exc:
        await _run(svc, title="b")
    assert exc.value.scope == "session"
    assert client.create_calls == 1


async def test_total_limit_blocks_all_sessions(tmp_path: Path) -> None:
    svc, client, _, _ = _service(tmp_path, total=1)
    await _run(svc, session="s1", title="a")
    with pytest.raises(QuotaExceededError) as exc:
        await _run(svc, session="s2", title="b")
    assert exc.value.scope == "total"
    assert client.create_calls == 1


@pytest.mark.parametrize(
    ("scenario", "error", "code"),
    [
        (MockScenario.FAILED, TryonFailedError, "GENERATION_FAILED"),
        (MockScenario.PERSON_REJECTED, PhotoRejectedError, "PERSON_PHOTO_REJECTED"),
        (MockScenario.GARMENT_REJECTED, PhotoRejectedError, "GARMENT_REJECTED"),
        (MockScenario.RATE_LIMITED, RateLimitedError, "RATE_LIMITED"),
        (MockScenario.SERVER_ERROR, ClothsyUnavailableError, "UPSTREAM_UNAVAILABLE"),
        (MockScenario.TIMEOUT, ClothsyTimeoutError, "TIMEOUT"),
    ],
)
async def test_failures_refund_quota_and_are_not_cached(
    tmp_path: Path, scenario: MockScenario, error: type[ClothsyError], code: str
) -> None:
    svc, _, quota, _ = _service(tmp_path, scenario=scenario)
    with pytest.raises(error) as exc:
        await _run(svc)
    assert exc.value.code == code
    assert exc.value.user_message.isascii() and exc.value.user_message.strip()
    assert quota.status("s1").total_used == 0

    # 失敗不寫快取：再試一次仍然會呼叫上游（並再次失敗）
    with pytest.raises(error):
        await _run(svc)


async def test_photo_rejection_messages_explain_how_to_fix(tmp_path: Path) -> None:
    svc, _, _, _ = _service(tmp_path, scenario=MockScenario.PERSON_REJECTED)
    with pytest.raises(PhotoRejectedError) as exc:
        await _run(svc)
    assert "full-body" in exc.value.user_message
    assert exc.value.http_status == 422


async def test_title_too_long_is_rejected_without_spending(tmp_path: Path) -> None:
    svc, client, quota, _ = _service(tmp_path)
    with pytest.raises(ClothsyValidationError):
        await _run(svc, title="x" * 121)
    assert client.create_calls == 0
    assert quota.status("s1").total_used == 0


async def test_concurrent_identical_requests_spend_one_credit(tmp_path: Path) -> None:
    svc, client, quota, _ = _service(tmp_path)
    results = await asyncio.gather(*[_run(svc, session=f"s{i}") for i in range(4)])
    assert client.create_calls == 1
    assert sum(not r.cached for r in results) == 1
    assert quota.status("s0").total_used == 1


async def test_mock_idempotency_key_returns_same_job() -> None:
    client = MockClothsyClient()
    p = await client.upload_image(PERSON, "image/jpeg")
    g = await client.upload_image(GARMENT, "image/jpeg")
    a = await client.create_tryon(TryonRequest(p, g), "key-1")
    b = await client.create_tryon(TryonRequest(p, g), "key-1")
    assert a.id == b.id
    assert client.create_calls == 1


async def test_mock_reports_processing_before_success() -> None:
    client = MockClothsyClient(processing_polls=2)
    p = await client.upload_image(PERSON, "image/jpeg")
    g = await client.upload_image(GARMENT, "image/jpeg")
    job = await client.create_tryon(TryonRequest(p, g), "k")
    statuses = [job.status]
    for _ in range(3):
        statuses.append((await client.get_tryon(job.id)).status)
    assert statuses == ["queued", "processing", "processing", "succeeded"]


async def test_mock_rejects_unknown_image_and_bad_type() -> None:
    client = MockClothsyClient()
    with pytest.raises(ClothsyValidationError, match="expired"):
        await client.create_tryon(TryonRequest("img_nope", "img_nope"), "k")
    with pytest.raises(ClothsyValidationError, match="JPEG and PNG"):
        await client.upload_image(b"x", "image/webp")
