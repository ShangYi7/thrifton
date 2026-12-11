"""煙霧指令只用假的 HTTP：缺 key／上限拒絕、單次流程與報告不洩漏金鑰。"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from app.config import Settings
from app.live_quota import LiveQuotaLedger
from scripts import smoke_live


async def test_missing_key_and_cap_block_before_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("不應送出 HTTP")

    monkeypatch.setattr(httpx, "AsyncClient", forbidden)
    settings = Settings(_env_file=None, clothsy_api_key=None, live_credit_db_path=str(tmp_path / "ledger.db"))
    assert await smoke_live.smoke(settings) == 1
    settings.clothsy_api_key = SecretStr("clothsy_dummy_test_only")
    settings.live_credit_hard_cap = 0
    assert await smoke_live.smoke(settings) == 1


@pytest.mark.parametrize("reject", [False, True])
async def test_smoke_single_flow_with_fake_http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reject: bool) -> None:
    monkeypatch.setattr(smoke_live, "PROJECT_ROOT", tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "data").mkdir()
    calls: list[str] = []
    original_client = httpx.AsyncClient

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        if request.url.path.endswith("/images"):
            return httpx.Response(201, json={"id": "img_1"})
        if request.url.path.endswith("/tryons"):
            if reject:
                return httpx.Response(422, json={"code": "PERSON_PHOTO_REJECTED", "error": "not a person"})
            return httpx.Response(202, json={"id": "j", "status": "pending"})
        if request.url.path.endswith("/tryons/j"):
            return httpx.Response(
                200, json={"id": "j", "status": "success", "resultUrl": "https://api.clothsyai.fabricvton.com/i/result"}
            )
        return httpx.Response(200, content=b"synthetic-result-with-ai-metadata", headers={"Content-Type": "image/jpeg"})

    def fake_client(*args: object, **kwargs: object) -> httpx.AsyncClient:
        # NOTE: 建構參數沿用產品設定，僅將連線替換為記憶體 transport。
        return original_client(
            transport=httpx.MockTransport(respond), timeout=75, base_url="https://api.clothsyai.fabricvton.com/api/v1/"
        )

    monkeypatch.setattr(httpx, "AsyncClient", fake_client)
    settings = Settings(
        _env_file=None,
        clothsy_api_key="clothsy_dummy_test_only",
        live_credit_db_path=str(tmp_path / "ledger.db"),
        clothsy_poll_interval_seconds=0.001,
    )
    assert await smoke_live.smoke(settings) == (1 if reject else 0)
    assert sum(path.endswith("/tryons") for path in calls) == 1
    report_text = next((tmp_path / "docs").glob("smoke-live-*.json")).read_text(encoding="utf-8")
    assert "clothsy_dummy_test_only" not in report_text
    report = json.loads(report_text)
    assert report["狀態"] == ("未完成" if reject else "成功")
    assert report["延遲"]["total_ms"] >= report["延遲"]["upload_ms"]
    ledger = LiveQuotaLedger(settings.live_credit_db_path, 6)
    assert ledger.status().used == (0 if reject else 1)
    if not reject:
        assert (tmp_path / report["本機結果"]).read_bytes() == b"synthetic-result-with-ai-metadata"
