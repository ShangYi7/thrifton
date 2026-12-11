"""離線唯讀展示：只能讀 manifest 列出的圖片，未設定時清楚回報。"""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.clothsy import MockClothsyClient
from app.imaging import ThresholdRemover
from app.main import create_app
from app.showcase import Showcase, ShowcaseCheck, ShowcaseItem, ShowcasePivot, ShowcaseScores
from tests.conftest import FakePersonDetector
from tests.test_api import IsolatedSettings


def _client(tmp_path: Path, showcase_dir: Path | None) -> TestClient:
    settings = IsolatedSettings(
        db_path=str(tmp_path / "api.db"),
        showcase_dir=str(showcase_dir) if showcase_dir else None,
    )
    client = MockClothsyClient()
    app = create_app(settings, remover=ThresholdRemover(), person_detector=FakePersonDetector(), client=client)
    return TestClient(app)


def _write_showcase(folder: Path) -> None:
    item = ShowcaseItem(
        id="pexels-1",
        author="Someone",
        source_url="https://www.pexels.com/photo/1/",
        gate="retake",
        score=40,
        checks=[ShowcaseCheck(id="framing", label="Framing", status="fail", advice="Step back.")],
        ab=ShowcaseScores(original=6, cleaned=4, verdict="Original won."),
        pivot=ShowcasePivot(status="blocked"),
        note="Cut off.",
        images=["original"],
    )
    (folder / "pexels-1").mkdir(parents=True)
    (folder / "pexels-1" / "original.jpg").write_bytes(b"\xff\xd8fake")
    (folder / "pexels-1" / "catalog.jpg").write_bytes(b"\xff\xd8not-listed")
    (folder / "secret.jpg").write_bytes(b"secret")
    (folder / "manifest.json").write_text(
        Showcase(generated="t", license="Pexels", items=[item]).model_dump_json(), encoding="utf-8"
    )


def test_unconfigured_showcase_reports_not_configured(tmp_path: Path) -> None:
    resp = _client(tmp_path, None).get("/showcase")
    assert resp.status_code == 200
    assert resp.json() == {"configured": False, "items": []}


def test_showcase_lists_items_and_serves_listed_images_only(tmp_path: Path) -> None:
    folder = tmp_path / "showcase"
    _write_showcase(folder)
    client = _client(tmp_path, folder)

    body = client.get("/showcase").json()
    assert body["configured"] is True
    assert [item["id"] for item in body["items"]] == ["pexels-1"]

    image = client.get("/showcase/pexels-1/original")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/jpeg"
    # 檔案存在但 manifest 沒列出、或編號格式不符、或種類不在白名單，都是 404／422
    assert client.get("/showcase/pexels-1/catalog").status_code == 404
    assert client.get("/showcase/pexels-2/original").status_code == 404
    assert client.get("/showcase/..%2Fsecret/original").status_code == 404
    assert client.get("/showcase/pexels-1/secret").status_code == 422


def test_broken_manifest_is_a_service_error_not_an_empty_list(tmp_path: Path) -> None:
    folder = tmp_path / "showcase"
    folder.mkdir()
    (folder / "manifest.json").write_text("{", encoding="utf-8")
    resp = _client(tmp_path, folder).get("/showcase")
    assert resp.status_code == 503
