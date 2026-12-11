"""HTTP 端點整合測試（mock client + ThresholdRemover + 假人物偵測器）。"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_settings import SettingsConfigDict

from app.clothsy import MockClothsyClient
from app.config import Settings
from app.imaging import ThresholdRemover
from app.main import SESSION_COOKIE, create_app
from tests.conftest import FakePersonDetector, make_garment_photo


class IsolatedSettings(Settings):
    """測試不讀本機設定檔，避免開發者的 live 設定改變測試行為。"""

    model_config = SettingsConfigDict(env_file=None)


def _app(
    tmp_path: Path,
    detector: FakePersonDetector | None = None,
    *,
    quota_total: int = 5,
    quota_per_session: int = 2,
    max_upload_mb: float = 15,
) -> TestClient:
    settings = IsolatedSettings(
        db_path=str(tmp_path / "api.db"),
        clothsy_mode="mock",
        quota_total=quota_total,
        quota_per_session=quota_per_session,
        max_upload_mb=max_upload_mb,
        clothsy_poll_interval_seconds=0.001,
    )
    app = create_app(
        settings,
        remover=ThresholdRemover(),
        person_detector=detector or FakePersonDetector(),
        client=MockClothsyClient(),
    )
    return TestClient(app)


def _tryon_form(person: bytes, garment: bytes, **fields: str) -> dict[str, object]:
    data = {"consent": "true", "adult_confirmed": "true", "title": "Blue tee", **fields}
    return {
        "files": {"person": ("p.jpg", person, "image/jpeg"), "garment": ("g.jpg", garment, "image/jpeg")},
        "data": data,
    }


def test_health(tmp_path: Path) -> None:
    resp = _app(tmp_path).get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok", "clothsy_mode": "mock"}


def test_live_mode_without_key_refuses_to_start() -> None:
    with pytest.raises(ValueError, match="CLOTHSY_API_KEY"):
        IsolatedSettings(clothsy_mode="live", clothsy_api_key=None)


@pytest.mark.parametrize("legacy", ["rembg", "u2net"])
def test_legacy_engine_names_map_to_u2net(legacy: str) -> None:
    assert IsolatedSettings(garment_remover=legacy).garment_remover == "u2net"


def test_unlicensed_cloth_seg_engine_is_refused() -> None:
    # 權重沒有授權的模型不能被設定檔默默換回來
    with pytest.raises(ValueError, match="no stated license"):
        IsolatedSettings(garment_remover="cloth_seg")


def test_garment_clean_returns_image_and_report(tmp_path: Path, garment_photo: bytes) -> None:
    resp = _app(tmp_path).post("/garment/clean", files={"file": ("shirt.jpg", garment_photo, "image/jpeg")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["image"].startswith("data:image/jpeg;base64,")
    assert body["report"]["ok_to_submit"] is True
    assert {c["id"] for c in body["report"]["checks"]} == {
        "blur",
        "resolution",
        "coverage",
        "framing",
        "single_garment",
        "no_extras",
    }
    assert body["original"] == {"width": 1200, "height": 1600}
    assert resp.cookies.get(SESSION_COOKIE)


def test_garment_clean_without_garment_returns_null_image(tmp_path: Path) -> None:
    resp = _app(tmp_path).post("/garment/clean", files={"file": ("x.jpg", make_garment_photo(boxes=[]), "image/jpeg")})
    assert resp.status_code == 200
    assert resp.json()["image"] is None
    assert resp.json()["report"]["ok_to_submit"] is False


def test_garment_clean_rejects_non_image(tmp_path: Path) -> None:
    resp = _app(tmp_path).post("/garment/clean", files={"file": ("x.txt", b"hello", "text/plain")})
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "INVALID_IMAGE"


def test_garment_clean_rejects_oversized_upload(tmp_path: Path) -> None:
    client = _app(tmp_path, max_upload_mb=0.01)
    resp = client.post("/garment/clean", files={"file": ("big.jpg", b"0" * 20_000, "image/jpeg")})
    assert resp.status_code == 413


def test_tryon_requires_consent(tmp_path: Path, person_photo: bytes, garment_photo: bytes) -> None:
    resp = _app(tmp_path).post("/tryon", **_tryon_form(person_photo, garment_photo, adult_confirmed="false"))
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "CONSENT_REQUIRED"


def test_tryon_success_then_cached(tmp_path: Path, person_photo: bytes, garment_photo: bytes) -> None:
    client = _app(tmp_path)
    first = client.post("/tryon", **_tryon_form(person_photo, garment_photo))
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False
    assert body["result_image"].startswith("data:image/jpeg;base64,")
    assert body["quota"]["session_used"] == 1

    second = client.post("/tryon", **_tryon_form(person_photo, garment_photo))
    assert second.json()["cached"] is True
    assert second.json()["quota"]["session_used"] == 1


def test_tryon_session_quota_returns_429(tmp_path: Path, person_photo: bytes, garment_photo: bytes) -> None:
    client = _app(tmp_path, quota_per_session=1)
    assert client.post("/tryon", **_tryon_form(person_photo, garment_photo, title="a")).status_code == 200
    resp = client.post("/tryon", **_tryon_form(person_photo, garment_photo, title="b"))
    assert resp.status_code == 429
    assert resp.json()["error"]["code"] == "QUOTA_EXCEEDED_SESSION"


def test_tryon_blocks_bad_person_photo_before_spending(
    tmp_path: Path, person_photo: bytes, garment_photo: bytes
) -> None:
    client = _app(tmp_path, detector=FakePersonDetector(poses=[]))
    resp = client.post("/tryon", **_tryon_form(person_photo, garment_photo))
    assert resp.status_code == 422
    err = resp.json()["error"]
    assert err["code"] == "PERSON_PHOTO_CHECK_FAILED"
    assert err["report"]["ok_to_submit"] is False
    assert client.get("/quota").json()["total_used"] == 0


def test_person_check_endpoint(tmp_path: Path, person_photo: bytes) -> None:
    resp = _app(tmp_path).post(
        "/person/check",
        files={"file": ("me.jpg", person_photo, "image/jpeg")},
        data={"consent": "true", "adult_confirmed": "true"},
    )
    assert resp.status_code == 200
    assert resp.json()["ok_to_submit"] is True


@pytest.mark.parametrize("boxes", [[], [(80, 150, 600, 700), (900, 150, 600, 700)]])
def test_tryon_blocks_bad_garment_before_spending(
    tmp_path: Path,
    person_photo: bytes,
    boxes: list[tuple[int, int, int, int]],
) -> None:
    client = _app(tmp_path)
    garment = make_garment_photo(size=(1600, 1000), boxes=boxes)
    response = client.post("/tryon", **_tryon_form(person_photo, garment))
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "GARMENT_PHOTO_CHECK_FAILED"
    assert client.get("/quota").json()["total_used"] == 0


def test_empty_background_has_all_quality_checks(tmp_path: Path) -> None:
    response = _app(tmp_path).post(
        "/garment/clean",
        files={"file": ("empty.jpg", make_garment_photo(boxes=[]), "image/jpeg")},
    )
    assert {check["id"] for check in response.json()["report"]["checks"]} == {
        "blur",
        "resolution",
        "coverage",
        "framing",
        "single_garment",
    }


def test_cross_site_post_is_blocked_before_processing(tmp_path: Path, garment_photo: bytes) -> None:
    response = _app(tmp_path).post(
        "/garment/clean",
        files={"file": ("shirt.jpg", garment_photo, "image/jpeg")},
        headers={"Origin": "https://untrusted.invalid"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "ORIGIN_NOT_ALLOWED"


def test_local_frontend_origin_is_allowed(tmp_path: Path, garment_photo: bytes) -> None:
    response = _app(tmp_path).post(
        "/garment/clean",
        files={"file": ("shirt.jpg", garment_photo, "image/jpeg")},
        headers={"Origin": "http://127.0.0.1:3000"},
    )
    assert response.status_code == 200


def test_auto_seed_demo_populates_empty_db_only_once(tmp_path: Path) -> None:
    db_path = str(tmp_path / "seeded.db")
    settings = Settings(_env_file=None, db_path=db_path, auto_seed_demo=True, garment_remover="threshold")
    app = create_app(settings, remover=ThresholdRemover(), person_detector=FakePersonDetector())
    with TestClient(app) as client:
        first = client.get("/listings").json()
        assert first["total"] == 3
    # 重啟後已有刊登，不重複新增
    app2 = create_app(settings, remover=ThresholdRemover(), person_detector=FakePersonDetector())
    with TestClient(app2) as client2:
        second = client2.get("/listings").json()
        assert second["total"] == 3


def test_live_quota_endpoint_reflects_live_hard_cap(tmp_path: Path) -> None:
    from app.clothsy import LiveClothsyClient
    from app.live_quota import LiveQuotaLedger

    ledger = LiveQuotaLedger(str(tmp_path / "live.db"), hard_cap=10)
    ledger.reserve("k1")
    ledger.observe("k1", "job-1", "succeeded")
    ledger.reserve("k2")  # pending 也計入已佔額度
    settings = Settings(
        _env_file=None,
        db_path=str(tmp_path / "app.db"),
        quota_total=30,
        quota_per_session=3,
        garment_remover="threshold",
    )
    live_client = LiveClothsyClient("clothsy_dummy_test_only", "https://example.invalid", ledger=ledger)
    app = create_app(settings, remover=ThresholdRemover(), person_detector=FakePersonDetector(), client=live_client)
    with TestClient(app) as client:
        quota = client.get("/quota").json()
        assert quota["total_limit"] == 10
        assert quota["total_used"] == 2
        assert quota["session_limit"] == 3
