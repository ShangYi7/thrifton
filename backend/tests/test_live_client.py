"""Live client 的重試、錯誤對應與輪詢。用 httpx.MockTransport，不連網、不花額度。"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from email.utils import format_datetime
from pathlib import Path

import httpx
import pytest

from app.clothsy import (
    ClothsyAuthError,
    ClothsyUnavailableError,
    LiveClothsyClient,
    PhotoRejectedError,
    RateLimitedError,
    TryonFailedError,
    TryonRequest,
    run_tryon,
)

API_KEY = "test-key-not-real"


@pytest.fixture(autouse=True)
def isolated_live_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LIVE_CREDIT_DB_PATH", str(tmp_path / "live.db"))


class Recorder:
    def __init__(self, responses: list[httpx.Response]) -> None:
        self.responses = responses
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.responses.pop(0)


async def _no_sleep(_: float) -> None:
    return None


def _client(recorder: Recorder, max_retries: int = 3) -> LiveClothsyClient:
    return LiveClothsyClient(
        API_KEY,
        "https://example.invalid/api/v1",
        transport=httpx.MockTransport(recorder),
        max_retries=max_retries,
        sleep=_no_sleep,
    )


async def test_create_sends_auth_idempotency_and_consent() -> None:
    rec = Recorder([httpx.Response(202, json={"id": "tr_1", "status": "queued"})])
    client = _client(rec)
    job = await client.create_tryon(TryonRequest("img_p", "img_g", "Blue tee"), "idem-1")
    assert job.id == "tr_1" and job.status == "queued"
    req = rec.requests[0]
    assert req.headers["Authorization"] == f"Bearer {API_KEY}"
    assert req.headers["Idempotency-Key"] == "idem-1"
    assert req.url.path == "/api/v1/tryons"
    body = json.loads(req.content)
    assert body == {"personImageId": "img_p", "garmentImageId": "img_g", "title": "Blue tee", "consent": True}


async def test_upload_returns_image_id_with_idempotency_key() -> None:
    rec = Recorder([httpx.Response(201, json={"id": "img_abc"})])
    image_id = await _client(rec).upload_image(b"\xff\xd8jpeg", "image/jpeg")
    assert image_id == "img_abc"
    assert rec.requests[0].headers["Idempotency-Key"].startswith("upload-")
    assert rec.requests[0].url.path == "/api/v1/images"


async def test_unusual_5xx_also_retries() -> None:
    rec = Recorder([httpx.Response(501), httpx.Response(202, json={"id": "tr_1", "status": "queued"})])
    assert (await _client(rec).create_tryon(TryonRequest("p", "g"), "k")).id == "tr_1"
    assert len(rec.requests) == 2


async def test_429_then_success_retries_with_same_key() -> None:
    rec = Recorder(
        [
            httpx.Response(429, headers={"Retry-After": "1"}),
            httpx.Response(503),
            httpx.Response(202, json={"id": "tr_1", "status": "queued"}),
        ]
    )
    job = await _client(rec).create_tryon(TryonRequest("p", "g"), "idem-x")
    assert job.id == "tr_1"
    assert len(rec.requests) == 3
    assert {r.headers["Idempotency-Key"] for r in rec.requests} == {"idem-x"}


async def test_persistent_5xx_raises_unavailable_after_retries() -> None:
    rec = Recorder([httpx.Response(502) for _ in range(3)])
    with pytest.raises(ClothsyUnavailableError):
        await _client(rec, max_retries=2).create_tryon(TryonRequest("p", "g"), "k")
    assert len(rec.requests) == 3


async def test_persistent_429_raises_rate_limited() -> None:
    rec = Recorder([httpx.Response(429) for _ in range(2)])
    with pytest.raises(RateLimitedError):
        await _client(rec, max_retries=1).create_tryon(TryonRequest("p", "g"), "k")


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"error": {"code": "PERSON_PHOTO_REJECTED", "message": "no person"}}, "PERSON_PHOTO_REJECTED"),
        ({"code": "GARMENT_REJECTED"}, "GARMENT_REJECTED"),
    ],
)
async def test_422_maps_to_photo_rejected_without_retry(body: dict[str, object], code: str) -> None:
    rec = Recorder([httpx.Response(422, json=body)])
    with pytest.raises(PhotoRejectedError) as exc:
        await _client(rec).create_tryon(TryonRequest("p", "g"), "k")
    assert exc.value.code == code
    assert len(rec.requests) == 1


async def test_401_is_not_retried_and_does_not_leak_key() -> None:
    rec = Recorder([httpx.Response(401, json={"message": "bad key"})])
    with pytest.raises(ClothsyAuthError) as exc:
        await _client(rec).create_tryon(TryonRequest("p", "g"), "k")
    assert len(rec.requests) == 1
    assert API_KEY not in exc.value.user_message


async def test_network_error_is_retried() -> None:
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("boom", request=request)
        return httpx.Response(200, json={"id": "tr_1", "status": "processing"})

    client = LiveClothsyClient(
        API_KEY, "https://example.invalid", transport=httpx.MockTransport(handler), sleep=_no_sleep
    )
    job = await client.get_tryon("tr_1")
    assert job.status == "processing"
    assert calls["n"] == 2


async def test_run_tryon_polls_until_success() -> None:
    rec = Recorder(
        [
            httpx.Response(202, json={"id": "tr_1", "status": "queued"}),
            httpx.Response(200, json={"id": "tr_1", "status": "processing"}),
            httpx.Response(200, json={"id": "tr_1", "status": "succeeded", "resultImageUrl": "https://cdn/x.jpg"}),
        ]
    )
    result = await run_tryon(_client(rec), TryonRequest("p", "g"), "k", poll_interval=0, sleep=_no_sleep)
    assert result.result_url == "https://cdn/x.jpg"
    assert [r.method for r in rec.requests] == ["POST", "GET", "GET"]


async def test_run_tryon_failed_status_raises() -> None:
    rec = Recorder(
        [
            httpx.Response(202, json={"id": "tr_1", "status": "queued"}),
            httpx.Response(200, json={"id": "tr_1", "status": "failed", "error": {"code": "X", "message": "nope"}}),
        ]
    )
    with pytest.raises(TryonFailedError):
        await run_tryon(_client(rec), TryonRequest("p", "g"), "k", poll_interval=0, sleep=_no_sleep)


async def test_retry_after_seconds_and_http_date_are_not_shortened() -> None:
    waits: list[float] = []

    async def record_sleep(delay: float) -> None:
        waits.append(delay)

    rec = Recorder(
        [
            httpx.Response(429, headers={"Retry-After": "120"}),
            httpx.Response(503, headers={"Retry-After": format_datetime(datetime.now(UTC) + timedelta(seconds=180))}),
            httpx.Response(500),
            httpx.Response(202, json={"id": "j", "status": "pending"}),
        ]
    )
    client = LiveClothsyClient(
        API_KEY,
        "https://example.invalid",
        transport=httpx.MockTransport(rec),
        sleep=record_sleep,
    )
    try:
        await client.create_tryon(TryonRequest("p", "g"), "stable-key")
        assert waits[0] >= 120
        assert 178 < waits[1] <= 180
        assert 4 <= waits[2] <= 5
        assert len({r.headers["Idempotency-Key"] for r in rec.requests}) == 1
    finally:
        await client.aclose()


async def test_upload_create_poll_flow_defaults_to_two_and_half_seconds() -> None:
    waits: list[float] = []

    async def record_sleep(delay: float) -> None:
        waits.append(delay)

    rec = Recorder(
        [
            httpx.Response(201, json={"id": "p"}),
            httpx.Response(201, json={"id": "g"}),
            httpx.Response(202, json={"id": "j", "status": "pending"}),
            httpx.Response(200, json={"id": "j", "status": "success", "resultUrl": "https://cdn.invalid/i"}),
        ]
    )
    client = _client(rec)
    try:
        p = await client.upload_image(b"person", "image/jpeg")
        g = await client.upload_image(b"garment", "image/jpeg")
        await run_tryon(client, TryonRequest(p, g), "cache-hash-key", sleep=record_sleep)
        assert waits == [2.5]
        assert [r.url.path for r in rec.requests] == [
            "/api/v1/images",
            "/api/v1/images",
            "/api/v1/tryons",
            "/api/v1/tryons/j",
        ]
        assert rec.requests[0].extensions["timeout"]["read"] >= 70
    finally:
        await client.aclose()


async def test_live_contract_matches_observed_clothsy_responses() -> None:
    """鎖定 2026-12-11 實測的 Clothsy 真實回應形狀（expiresAt、pollUrl、pending 含 null resultUrl）。"""
    token = "a" * 76
    result_url = f"https://api.clothsyai.fabricvton.com/i/{token}"
    rec = Recorder(
        [
            httpx.Response(201, json={"id": "img_p", "expiresAt": "2026-12-12T06:50:00.000Z"}),
            httpx.Response(201, json={"id": "img_g", "expiresAt": "2026-12-12T06:50:01.000Z"}),
            httpx.Response(
                202,
                json={"id": "tr_live", "status": "pending", "pollUrl": "/api/v1/tryons/tr_live"},
            ),
            httpx.Response(200, json={"id": "tr_live", "status": "pending", "resultUrl": None}),
            httpx.Response(200, json={"id": "tr_live", "status": "success", "resultUrl": result_url}),
        ]
    )
    client = _client(rec)
    try:
        p = await client.upload_image(b"person", "image/jpeg")
        g = await client.upload_image(b"garment", "image/jpeg")
        result = await run_tryon(
            client, TryonRequest(p, g, "Forest green striped shirt"), "live-shape-key", sleep=_no_sleep
        )
        assert result.job_id == "tr_live"
        assert result.result_url == result_url
        assert [r.url.path for r in rec.requests] == [
            "/api/v1/images",
            "/api/v1/images",
            "/api/v1/tryons",
            "/api/v1/tryons/tr_live",
            "/api/v1/tryons/tr_live",
        ]
    finally:
        await client.aclose()
