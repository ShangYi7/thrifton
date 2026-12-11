"""買家流程用合成圖驗證權限、失敗、持久化與排程；不呼叫外部服務。"""

from __future__ import annotations

import asyncio
import hashlib
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.clothsy import MockClothsyClient
from app.clothsy.base import TryonJob, TryonRequest
from app.demo import DemoAwareDetector, garment_image, mannequin_image
from app.imaging import ThresholdRemover, prepare_photo_for_upload
from app.imaging.io import decode_image
from app.listings import ListingFields, ListingRepository, ListingService
from app.main import create_app
from app.retention import cleanup_loop
from app.storage import CachedTryon, Database, QuotaLedger, TryonCache
from app.tryon_service import TryonService
from tests.conftest import FakePersonDetector
from tests.test_api import IsolatedSettings


class CapturingClient(MockClothsyClient):
    def __init__(self, scenario: str = "success") -> None:
        super().__init__(scenario, processing_polls=0)
        self.requests: list[TryonRequest] = []

    async def create_tryon(self, request: TryonRequest, idempotency_key: str) -> TryonJob:
        self.requests.append(request)
        return await super().create_tryon(request, idempotency_key)


def buyer_app(tmp_path: Path, upstream: CapturingClient | None = None, quota: int = 10) -> TestClient:
    return TestClient(
        create_app(
            IsolatedSettings(
                db_path=str(tmp_path / "buyer.db"),
                clothsy_mode="mock",
                quota_total=quota,
                quota_per_session=quota,
                clothsy_poll_interval_seconds=0.001,
            ),
            remover=ThresholdRemover(),
            person_detector=FakePersonDetector(),
            client=upstream or CapturingClient(),
        )
    )


def publish(client: TestClient, title: str = "A forest tee") -> str:
    result = client.post(
        "/listings",
        data={"title": title, "size": "M", "price_cents": "2400"},
        files={"file": ("shirt.jpg", garment_image(), "image/jpeg")},
    )
    assert result.status_code == 201, result.text
    return str(result.json()["id"])


def person_form() -> dict[str, object]:
    return {
        "files": {"person": ("person.jpg", mannequin_image(), "image/jpeg")},
        "data": {"consent": "true", "adult_confirmed": "true"},
    }


def test_publish_survives_restart_and_serves_both_photos(tmp_path: Path) -> None:
    client = buyer_app(tmp_path)
    assert client.get("/listings").json() == {"items": [], "total": 0}
    listing_id = publish(client)
    body = client.get(f"/listings/{listing_id}").json()
    assert (body["title"], body["size"], body["price_cents"], body["is_owner"]) == ("A forest tee", "M", 2400, True)
    restarted = buyer_app(tmp_path)
    assert restarted.get("/listings").json()["total"] == 1
    before = restarted.get(f"/listings/{listing_id}/photo/original")
    after = restarted.get(f"/listings/{listing_id}/photo/cleaned")
    assert before.status_code == after.status_code == 200
    assert before.content != after.content
    assert before.headers["content-type"] == "image/jpeg"
    assert restarted.get(f"/listings/{listing_id}").json()["is_owner"] is False


@pytest.mark.parametrize(
    "title,size,price", [("x" * 121, "M", "1"), (" ", "M", "1"), ("A", " ", "1"), ("A", "M", "0"), ("A", "M", "-10")]
)
def test_invalid_listing_fields_rejected(tmp_path: Path, title: str, size: str, price: str) -> None:
    client = buyer_app(tmp_path)
    response = client.post(
        "/listings",
        data={"title": title, "size": size, "price_cents": price},
        files={"file": ("x.jpg", garment_image(), "image/jpeg")},
    )
    assert response.status_code == 422
    assert client.get("/listings").json()["total"] == 0


def test_delete_requires_owner_and_missing_listing_has_404(tmp_path: Path) -> None:
    seller = buyer_app(tmp_path)
    listing_id = publish(seller)
    stranger = buyer_app(tmp_path)
    assert stranger.delete(f"/listings/{listing_id}").status_code == 403
    assert seller.delete(f"/listings/{listing_id}", headers={"origin": "https://evil.invalid"}).status_code == 403
    assert seller.delete(f"/listings/{listing_id}").status_code == 204
    assert seller.get(f"/listings/{listing_id}").status_code == 404
    assert seller.post(f"/tryon/listing/{listing_id}", **person_form()).status_code == 404


def test_person_check_requires_both_confirmations(tmp_path: Path) -> None:
    client = buyer_app(tmp_path)
    response = client.post("/person/check", files={"file": ("p.jpg", mannequin_image(), "image/jpeg")})
    assert response.status_code == 400
    listing_id = publish(client)
    form = person_form()
    form["data"] = {"consent": "true", "adult_confirmed": "false"}
    assert client.post(f"/tryon/listing/{listing_id}", **form).status_code == 400
    assert client.get("/quota").json()["total_used"] == 0


def test_title_forwarded_unchanged_and_result_not_publicly_cached(tmp_path: Path) -> None:
    upstream = CapturingClient()
    client = buyer_app(tmp_path, upstream)
    title = "A" * 118 + "👕✨"
    listing_id = publish(client, title)
    result = client.post(f"/tryon/listing/{listing_id}", **person_form())
    assert result.status_code == 200, result.text
    assert upstream.requests[0].title == title
    assert upstream.requests[0].source_variant == "original"
    assert result.headers["cache-control"] == "no-store"
    assert result.json()["result_image"].startswith("data:image/jpeg;base64,")
    assert client.post(f"/tryon/listing/{listing_id}", **person_form()).json()["cached"] is True


@pytest.mark.parametrize(
    "scenario,status,code",
    [
        ("person_rejected", 422, "PERSON_PHOTO_REJECTED"),
        ("rate_limited", 429, "RATE_LIMITED"),
        ("failed", 502, "GENERATION_FAILED"),
    ],
)
def test_buyer_failure_codes_and_refunds(tmp_path: Path, scenario: str, status: int, code: str) -> None:
    client = buyer_app(tmp_path, CapturingClient(scenario))
    listing_id = publish(client)
    result = client.post(f"/tryon/listing/{listing_id}", **person_form())
    assert result.status_code == status
    assert result.json()["error"]["code"] == code
    assert client.get("/quota").json()["total_used"] == 0


def test_quota_is_distinct_from_rate_limiting(tmp_path: Path) -> None:
    client = buyer_app(tmp_path, quota=0)
    listing_id = publish(client)
    result = client.post(f"/tryon/listing/{listing_id}", **person_form())
    assert result.status_code == 429
    assert result.json()["error"]["code"] == "QUOTA_EXCEEDED_TOTAL"


def _mock_image_id(data: bytes) -> str:
    return "img_mock_" + hashlib.sha256(data).hexdigest()[:16]


def test_listing_tryon_sends_seller_original_not_catalog_photo(tmp_path: Path) -> None:
    # A/B 與重測：Clothsy 吃原圖比較準，白底整理圖只給商品列表用
    upstream = CapturingClient()
    client = buyer_app(tmp_path, upstream)
    listing_id = publish(client)
    original = client.get(f"/listings/{listing_id}/photo/original").content
    catalog = client.get(f"/listings/{listing_id}/photo/cleaned").content
    assert client.post(f"/tryon/listing/{listing_id}", **person_form()).status_code == 200
    assert upstream.requests[0].garment_image_id == _mock_image_id(original)
    assert upstream.requests[0].garment_image_id != _mock_image_id(catalog)


def test_direct_tryon_sends_prepared_original_after_gate(tmp_path: Path) -> None:
    upstream = CapturingClient()
    client = buyer_app(tmp_path, upstream)
    form = person_form()
    form["files"] = {
        "person": ("person.jpg", mannequin_image(), "image/jpeg"),
        "garment": ("shirt.jpg", garment_image(), "image/jpeg"),
    }
    result = client.post("/tryon", **form)
    assert result.status_code == 200, result.text
    assert upstream.requests[0].garment_image_id == _mock_image_id(prepare_photo_for_upload(garment_image()))


def test_compare_route_is_gone(tmp_path: Path) -> None:
    # 兩種輸入的比較已經有結論，不再讓買家花兩次額度
    client = buyer_app(tmp_path)
    listing_id = publish(client)
    assert client.post(f"/compare/{listing_id}", **person_form()).status_code in {404, 405}
    assert client.get("/quota").json()["total_used"] == 0


def test_demo_detector_only_accepts_exact_fixture() -> None:
    fallback = FakePersonDetector(poses=[])
    detector = DemoAwareDetector(fallback)
    assert len(detector.detect(decode_image(mannequin_image()))) == 1
    assert detector.detect(decode_image(garment_image())) == []
    assert fallback.calls == 1


async def test_mock_does_not_reject_original_photos() -> None:
    # mock 不再假設原圖比較容易被拒；那和真實測試結果相反
    client = MockClothsyClient()
    person = await client.upload_image(mannequin_image(), "image/jpeg")
    for index in range(8):
        garment = await client.upload_image(garment_image((40 + index * 3, 82, 65)), "image/jpeg")
        job = await client.create_tryon(TryonRequest(person, garment, "tee", "original"), f"original-{index}")
        assert job.status == "queued"


async def test_identical_photo_bytes_do_not_share_variant_cache(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "variant.db"))
    upstream = CapturingClient()
    service = TryonService(upstream, TryonCache(db, 86400), QuotaLedger(db, 10, 10), poll_interval=0.001)
    fields = {
        "session_id": "buyer",
        "person_image": mannequin_image(),
        "person_content_type": "image/jpeg",
        "garment_image": garment_image(),
        "garment_content_type": "image/jpeg",
        "title": "Tee",
    }
    await service.try_on(**fields, source_variant="cleaned")
    await service.try_on(**fields, source_variant="original")
    assert [item.source_variant for item in upstream.requests] == ["cleaned", "original"]


def test_pagination_and_bounds(tmp_path: Path) -> None:
    client = buyer_app(tmp_path)
    publish(client, "first")
    publish(client, "second")
    page = client.get("/listings?limit=1&offset=1").json()
    assert page["total"] == 2 and page["items"][0]["title"] == "first"
    assert client.get("/listings?limit=1000").status_code == 422


def test_cleanup_on_startup_without_traffic(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "buyer.db"))
    cache = TryonCache(db, 86400)
    cache.put("old", CachedTryon("job", None, b"sensitive", "image/jpeg", 1, time.time() - 86400))
    cache.put("new", CachedTryon("job2", None, b"recent", "image/jpeg", 1, time.time()))
    with buyer_app(tmp_path), db.connect() as conn:
        assert conn.execute("SELECT key FROM tryon_cache").fetchall() == [("new",)]
    assert b"sensitive" not in Path(db.path).read_bytes()


async def test_periodic_cleanup_runs_without_requests(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "cleanup.db"))
    cache = TryonCache(db, 0.06)
    cache.put("k", CachedTryon("job", None, b"private", "image/jpeg", 1, time.time()))
    task = asyncio.create_task(cleanup_loop(cache, 0.01))
    try:
        await asyncio.sleep(0.09)
        with db.connect() as conn:
            assert conn.execute("SELECT COUNT(*) FROM tryon_cache").fetchone()[0] == 0
    finally:
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


def test_retention_cannot_exceed_24_hours() -> None:
    with pytest.raises(ValueError):
        IsolatedSettings(cache_ttl_hours=25)


def test_repository_does_not_store_person_original(tmp_path: Path) -> None:
    db = Database(str(tmp_path / "schema.db"))
    service = ListingService(ListingRepository(db), ThresholdRemover())
    service.publish(ListingFields(title="A tee", size="M", price_cents=100), garment_image(), "seller")
    with db.connect() as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert tables == {"listings", "tryon_cache", "quota_usage", "sqlite_sequence"}
