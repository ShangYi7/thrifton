"""一次完整 live 試穿；預設只送自行繪製的 CC0 合成人偶與合成衣服。"""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import asdict
from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from app.clothsy import LiveClothsyClient, TryonJob, TryonRequest, run_tryon
from app.config import PROJECT_ROOT, Settings
from app.demo import garment_image, mannequin_image
from app.imaging import ThresholdRemover, clean_garment
from app.live_quota import LiveQuotaLedger
from app.storage import compute_tryon_key, idempotency_key_for

logger = logging.getLogger(__name__)


class TimedLiveClient(LiveClothsyClient):
    """沿用產品 client，只在公開操作外圍量測耗時，包含重試等待。"""

    def __init__(self, settings: Settings, ledger: LiveQuotaLedger) -> None:
        assert settings.clothsy_api_key is not None
        super().__init__(
            settings.clothsy_api_key.get_secret_value(),
            settings.clothsy_base_url,
            timeout=settings.clothsy_timeout_seconds,
            max_retries=settings.clothsy_max_retries,
            ledger=ledger,
        )
        self.timings: dict[str, float] = {"upload_ms": 0, "create_ms": 0, "poll_http_ms": 0}

    async def upload_image(self, data: bytes, content_type: str) -> str:
        started = time.monotonic()
        try:
            return await super().upload_image(data, content_type)
        finally:
            self.timings["upload_ms"] += (time.monotonic() - started) * 1000

    async def create_tryon(self, request: TryonRequest, idempotency_key: str) -> TryonJob:
        started = time.monotonic()
        try:
            return await super().create_tryon(request, idempotency_key)
        finally:
            self.timings["create_ms"] += (time.monotonic() - started) * 1000

    async def get_tryon(self, job_id: str) -> TryonJob:
        started = time.monotonic()
        try:
            return await super().get_tryon(job_id)
        finally:
            self.timings["poll_http_ms"] += (time.monotonic() - started) * 1000


async def save_result(url: str, destination: str) -> None:
    """只接受官方主機，無憑證下載且不跟隨重導；保留原始 AI 標記。"""
    parsed = urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "api.clothsyai.fabricvton.com"
        or parsed.port not in (None, 443)
        or parsed.username
        or parsed.password
    ):
        raise ValueError("Result host requires operator review")
    async with (
        httpx.AsyncClient(timeout=75, follow_redirects=False) as client,
        client.stream("GET", url) as response,
    ):
        if response.status_code != 200 or response.headers.get("content-type", "").split(";")[0] not in (
            "image/jpeg",
            "image/png",
        ):
            raise ValueError("Invalid result response")
        content = bytearray()
        async for chunk in response.aiter_bytes():
            content.extend(chunk)
            if len(content) > 15 * 1024 * 1024:
                raise ValueError("Result image too large")
    (PROJECT_ROOT / destination).write_bytes(content)


async def smoke(settings: Settings) -> int:
    # NOTE: 先檢查 key 與上限，不能因為測試操作先送出任何上傳。
    key = settings.clothsy_api_key.get_secret_value().strip() if settings.clothsy_api_key else ""
    if not key or not key.startswith("clothsy_"):
        logger.error("請先在專案根目錄 .env 放入有效的 CLOTHSY_API_KEY；未送出請求。")
        return 1
    ledger = LiveQuotaLedger(settings.live_credit_db_path, settings.live_credit_hard_cap)
    before = ledger.status()
    if before.remaining < 1:
        logger.error("本機 live 硬上限沒有剩餘額度；請先查帳，未送出請求。")
        return 1
    garment = clean_garment(garment_image(), ThresholdRemover())
    if garment.jpeg is None or not garment.report.ok_to_submit:
        logger.error("合成衣服未通過整理檢查；未送出請求。")
        return 1
    person = mannequin_image()
    title = "Forest green striped shirt"
    cache_key = compute_tryon_key(person, garment.jpeg, title)
    was_used = ledger.is_used(idempotency_key_for(cache_key))
    client = TimedLiveClient(settings, ledger)
    started = time.monotonic()
    finished = None
    status, failure, download = "未完成", None, None
    try:
        person_id = await client.upload_image(person, "image/jpeg")
        garment_id = await client.upload_image(garment.jpeg, "image/jpeg")
        result = await run_tryon(
            client,
            TryonRequest(person_id, garment_id, title),
            idempotency_key_for(cache_key),
            poll_interval=settings.clothsy_poll_interval_seconds,
            max_wait=settings.clothsy_max_wait_seconds,
        )
        finished = time.monotonic()
        status = "成功"
        if not result.result_url:
            failure = "上游成功回應缺少結果 URL"
        if result.result_url:
            download = f"data/smoke-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%f')}.image"
            try:
                await save_result(result.result_url, download)
            except Exception as exc:
                download = None
                failure = f"下載未完成：{type(exc).__name__}"
    except Exception as exc:
        # NOTE: 422 只記錄一次，不重跑整個流程，也不把上游原文或憑證寫進報告。
        failure = type(exc).__name__
        # NOTE: 只保存固定的公開錯誤碼，不保存上游原文，防止憑證或私人內容被回顯。
        code = getattr(exc, "code", None)
        if code in {"PERSON_PHOTO_REJECTED", "GARMENT_REJECTED", "IMAGE_REJECTED", "INVALID_REQUEST"}:
            failure += f"：{code}"
    finally:
        total = ((finished or time.monotonic()) - started) * 1000
        await client.aclose()
    timing = {name: round(value, 1) for name, value in client.timings.items()}
    timing["total_ms"] = round(total, 1)
    timing["poll_with_wait_ms"] = round(max(0, total - timing["upload_ms"] - timing["create_ms"]), 1)
    after = ledger.status()
    report = {
        "時間": datetime.now(UTC).isoformat(),
        "狀態": status,
        "原因": failure,
        "素材": "自行繪製 CC0 合成人偶與合成衣服；非真人",
        "延遲": timing,
        "本次新增已用額度": int(ledger.is_used(idempotency_key_for(cache_key)) and not was_used),
        "本機帳本": asdict(after),
        "硬上限剩餘": after.remaining,
        "本機結果": download,
        "注意": "本機餘額不等於 Clothsy 帳戶餘額；pending 仍占上限；重跑相同素材沿用冪等鍵。",
    }
    report_path = PROJECT_ROOT / "docs" / f"smoke-live-{datetime.now(UTC).strftime('%Y%m%dT%H%M%S%f')}.json"
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("試穿%s；報告：%s", status, report_path.relative_to(PROJECT_ROOT))
    return 0 if status == "成功" and failure is None else 1


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # NOTE: httpx INFO 會列出結果 URL，因此煙霧測試禁止記錄 HTTP 層資訊。
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        code = asyncio.run(smoke(Settings()))
    except Exception as exc:
        logger.error("煙霧測試未完成：%s", type(exc).__name__)
        code = 1
    raise SystemExit(code)


if __name__ == "__main__":
    main()
