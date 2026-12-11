"""使用假的 HTTP 驗證真實支出帳本、逾時保留與硬上限，不連外。"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import pytest

from app.clothsy import ClothsyTimeoutError, LiveClothsyClient, PhotoRejectedError, TryonRequest
from app.live_quota import LiveQuotaLedger
from app.storage import QuotaExceededError


def test_atomic_cap_and_restart(tmp_path: Path) -> None:
    path = str(tmp_path / "ledger.db")
    ledger = LiveQuotaLedger(path, 6)

    def reserve(index: int) -> bool:
        try:
            ledger.reserve(str(index))
            return True
        except QuotaExceededError:
            return False

    with ThreadPoolExecutor(max_workers=8) as executor:
        assert sum(executor.map(reserve, range(12))) == 6
    assert LiveQuotaLedger(path, 6).status().pending == 6
    assert ledger.status().remaining == 0


def test_retries_share_slot_and_terminal_failed_refunds(tmp_path: Path) -> None:
    ledger = LiveQuotaLedger(str(tmp_path / "ledger.db"), 1)
    ledger.reserve("a")
    ledger.reserve("a")
    ledger.observe("a", "job", "processing")
    assert ledger.pending_jobs() == ["job"]
    ledger.observe(None, "job", "failed")
    assert ledger.status().refunded == 1
    assert ledger.status().used == 0
    ledger.reserve("b")
    with pytest.raises(QuotaExceededError):
        ledger.reserve("a")
    ledger.observe("b", "job2", "succeeded")
    ledger.reserve("b")
    assert ledger.status().used == 1
    assert ledger.status().pending == 0


async def test_client_cap_stops_http_and_success_is_recorded(tmp_path: Path) -> None:
    ledger = LiveQuotaLedger(str(tmp_path / "ledger.db"), 1)
    calls: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        calls.append(request.method)
        if request.method == "POST":
            return httpx.Response(202, json={"id": "j", "status": "pending"})
        return httpx.Response(200, json={"id": "j", "status": "success", "resultUrl": "https://example.invalid/i"})

    client = LiveClothsyClient(
        "dummy", "https://example.invalid", ledger=ledger, transport=httpx.MockTransport(respond)
    )
    try:
        await client.create_tryon(TryonRequest("p", "g"), "first-key")
        with pytest.raises(QuotaExceededError):
            await client.create_tryon(TryonRequest("p", "g"), "second-key")
        assert calls == ["POST"]
        await client.get_tryon("j")
        assert ledger.status().used == 1
        await client.create_tryon(TryonRequest("p", "g"), "first-key")
        assert calls == ["POST", "GET", "GET"]
    finally:
        await client.aclose()


@pytest.mark.parametrize("http_status", [422, 504])
async def test_only_confirmed_rejection_frees_credit(tmp_path: Path, http_status: int) -> None:
    ledger = LiveQuotaLedger(str(tmp_path / "ledger.db"), 1)

    def respond(request: httpx.Request) -> httpx.Response:
        if http_status == 504:
            raise httpx.ReadTimeout("dummy", request=request)
        return httpx.Response(422, json={"error": "invalid", "code": "PERSON_PHOTO_REJECTED"})

    client = LiveClothsyClient(
        "dummy",
        "https://example.invalid",
        ledger=ledger,
        transport=httpx.MockTransport(respond),
        max_retries=0,
    )
    try:
        with pytest.raises(PhotoRejectedError if http_status == 422 else ClothsyTimeoutError):
            await client.create_tryon(TryonRequest("p", "g"), "first-key")
        assert ledger.status().remaining == (1 if http_status == 422 else 0)
        if http_status == 504:
            from app.clothsy import ClothsyUnavailableError

            with pytest.raises(ClothsyUnavailableError, match="unresolved"):
                await client.create_tryon(TryonRequest("p", "g"), "first-key")
    finally:
        await client.aclose()
