"""Live client 的重試、錯誤對應與輪詢。用 httpx.MockTransport，不連網、不花額度。"""

from __future__ import annotations

import json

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
