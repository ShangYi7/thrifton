"""離線實驗的付費邊界測試；不使用真實 HTTP 或共享帳本。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.config import PROJECT_ROOT, Settings
from app.demo import garment_image, mannequin_image
from app.imaging import QualityReport
from scripts import ab_experiment


def test_private_image_directory_must_be_outside_repository(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="outside repository"):
        ab_experiment.external_directory(PROJECT_ROOT / "data" / "ab")
    assert ab_experiment.external_directory(tmp_path) == tmp_path.resolve()


async def test_pacing_covers_consecutive_http_requests(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    clock_values = iter([100.0, 100.0, 100.2, 105.1])

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(ab_experiment, "time", SimpleNamespace(monotonic=lambda: next(clock_values)))
    monkeypatch.setattr(ab_experiment.asyncio, "sleep", fake_sleep)
    pacer = ab_experiment.RequestPacer()
    request = httpx.Request("GET", "https://example.invalid")
    await pacer.wait(request)
    await pacer.wait(request)
    assert sleeps == pytest.approx([0.0, 4.9])


@pytest.mark.parametrize("scenario", ["cap", "quality", "rejected"])
async def test_paid_calls_respect_cap_quality_and_422(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, scenario: str
) -> None:
    root = tmp_path / "ab"
    (root / "garments").mkdir(parents=True)
    (root / "results").mkdir()
    (tmp_path / "synthetic").mkdir()
    (tmp_path / "synthetic" / "person-01-living-room.jpg").write_bytes(mannequin_image())
    garment = garment_image()
    (root / "garments" / "pexels-1.jpg").write_bytes(garment)
    (root / "results" / "pexels-1-cleaned.jpg").write_bytes(garment)
    monkeypatch.setattr(ab_experiment, "REPORT", tmp_path / "report.json")

    async def fake_account(settings: Settings, pacer: ab_experiment.RequestPacer) -> int:
        return 98

    async def no_wait(self: ab_experiment.RequestPacer, request: httpx.Request) -> None:
        pass

    monkeypatch.setattr(ab_experiment, "account", fake_account)
    monkeypatch.setattr(ab_experiment.RequestPacer, "wait", no_wait)
    creates: list[str] = []
    original_client = httpx.AsyncClient

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/images"):
            return httpx.Response(201, json={"id": "img_fake"})
        creates.append(request.url.path)
        return httpx.Response(422, json={"code": "GARMENT_REJECTED", "error": "Do not retain upstream text"})

    def fake_client(*args: object, **kwargs: object) -> httpx.AsyncClient:
        return original_client(
            transport=httpx.MockTransport(respond),
            base_url="https://api.clothsyai.fabricvton.com/api/v1/",
        )

    monkeypatch.setattr(httpx, "AsyncClient", fake_client)
    quality = QualityReport(checks=[], score=100, ok_to_submit=scenario != "quality")
    report = ab_experiment.Report(
        started="test",
        samples=[ab_experiment.Sample(id="pexels-1", sha256=hashlib.sha256(garment).hexdigest(), quality=quality)],
    )
    settings = Settings(
        _env_file=None,
        clothsy_api_key=SecretStr("clothsy_dummy_test_only"),
        live_credit_db_path=str(tmp_path / "quota.db"),
    )
    if scenario == "cap":
        report.attempts = [ab_experiment.Attempt(id=f"previous-{i}", variant="original") for i in range(32)]
        with pytest.raises(ValueError, match="attempt cap"):
            await ab_experiment.execute(root, ["pexels-1"], report, settings)
    else:
        await ab_experiment.execute(root, ["pexels-1"], report, settings)
    assert len(creates) == (2 if scenario == "rejected" else 0)
    if scenario == "rejected":
        assert all(attempt.failure == "PhotoRejectedError:GARMENT_REJECTED" for attempt in report.attempts)
        saved = (tmp_path / "report.json").read_text(encoding="utf-8")
        assert "Do not retain upstream text" not in saved
        assert "clothsy_dummy_test_only" not in saved


async def test_pivot_retest_never_submits_blocked_photos(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import pivot_retest

    root = tmp_path / "ab"
    (root / "pivot").mkdir(parents=True)
    (tmp_path / "synthetic").mkdir()
    (tmp_path / "synthetic" / "person-01-living-room.jpg").write_bytes(mannequin_image())
    (root / "pivot" / "pexels-2-catalog.jpg").write_bytes(garment_image())
    monkeypatch.setattr(pivot_retest, "REPORT", tmp_path / "pivot.json")

    async def fake_account(settings: Settings, pacer: ab_experiment.RequestPacer) -> int:
        return 68

    async def no_wait(self: ab_experiment.RequestPacer, request: httpx.Request) -> None:
        pass

    monkeypatch.setattr(pivot_retest, "account", fake_account)
    monkeypatch.setattr(ab_experiment.RequestPacer, "wait", no_wait)
    uploads: list[str] = []
    creates: list[str] = []
    original_client = httpx.AsyncClient

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("/images"):
            uploads.append(request.url.path)
            return httpx.Response(201, json={"id": "img_fake"})
        creates.append(request.url.path)
        return httpx.Response(422, json={"code": "GARMENT_REJECTED", "error": "upstream text"})

    def fake_client(*args: object, **kwargs: object) -> httpx.AsyncClient:
        return original_client(
            transport=httpx.MockTransport(respond),
            base_url="https://api.clothsyai.fabricvton.com/api/v1/",
        )

    monkeypatch.setattr(httpx, "AsyncClient", fake_client)
    blocked = QualityReport(checks=[], score=40, ok_to_submit=False)
    passed = QualityReport(checks=[], score=100, ok_to_submit=True)
    report = pivot_retest.PivotReport(
        started="test",
        engine="cloth_seg",
        decisions=[
            pivot_retest.Decision(id="pexels-1", sha256="a", quality=blocked, decision="blocked"),
            pivot_retest.Decision(id="pexels-2", sha256="b", quality=passed, decision="submitted"),
        ],
    )
    settings = Settings(
        _env_file=None,
        clothsy_api_key=SecretStr("clothsy_dummy_test_only"),
        live_credit_db_path=str(tmp_path / "quota.db"),
    )
    await pivot_retest.execute(root, report, settings)
    # 只有通過的那張上傳（人物＋衣服兩張）並建立一次
    assert len(uploads) == 2
    assert len(creates) == 1
    assert [attempt.id for attempt in report.attempts] == ["pexels-2"]
    assert report.attempts[0].failure == "PhotoRejectedError:GARMENT_REJECTED"
    # 再跑一次不重送
    await pivot_retest.execute(root, report, settings)
    assert len(creates) == 1
