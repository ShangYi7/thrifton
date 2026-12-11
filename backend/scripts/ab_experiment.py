"""離線 A/B 實驗：圖片在 repo 外，沿用正式整理與共用 live 帳本。"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
import time
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, TypeAdapter

from app.clothsy import TryonRequest, run_tryon
from app.config import PROJECT_ROOT, Settings
from app.imaging import QualityReport, RembgSegmenter, clean_garment, prepare_photo_for_upload
from app.live_quota import LiveQuotaLedger
from app.storage import compute_tryon_key, idempotency_key_for
from scripts.smoke_live import TimedLiveClient, save_result

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 32
REPORT = PROJECT_ROOT / "docs" / "ab-measurements.json"


class Sample(BaseModel):
    """只記錄公開素材編號、雜湊與既有品質報告。"""

    id: str
    sha256: str
    quality: QualityReport


class Attempt(BaseModel):
    """不保存上游訊息、工作 URL 或任何金鑰。"""

    id: str
    variant: Literal["original", "cleaned"]
    status: Literal["reserved", "success", "failed"] = "reserved"
    latency_ms: float | None = None
    failure: str | None = None
    http: list[dict[str, object]] = []


class Report(BaseModel):
    """中斷也保留已嘗試筆數，避免重啟後超出本輪上限。"""

    started: str
    samples: list[Sample] = []
    attempts: list[Attempt] = []
    account_before: int | None = None
    account_after: int | None = None

    def save(self) -> None:
        """以替換檔案保存，避免半份 JSON 讓重啟誤判額度。"""
        temporary = REPORT.with_suffix(".tmp")
        temporary.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(REPORT)


@dataclass
class RequestPacer:
    """全部 API 請求共用間距，連輪詢與重試也不超過每分鐘 12 次。"""

    last: float = 0

    async def wait(self, request: httpx.Request) -> None:
        await asyncio.sleep(max(0, self.last + 5.1 - time.monotonic()))
        self.last = time.monotonic()


def external_directory(path: Path) -> Path:
    """拒絕圖片落進 repo，包括經 junction 解析後位於 repo 的路徑。"""
    resolved = path.resolve()
    if resolved.is_relative_to(PROJECT_ROOT.resolve()):
        raise ValueError("Image paths must be outside repository")
    return resolved


def prepare(root: Path, ids: list[str], report: Report) -> None:
    """正式 rembg 整理，不改品質門檻；不合格仍記錄供分析。"""
    # NOTE: A/B 當時用舊版 u2net 去背＋6% 留白裁切；轉向後只能以 u2net 對照模式重建，輸出改為固定尺寸上架照。
    remover = RembgSegmenter("u2net")
    for sample_id in ids:
        if any(sample.id == sample_id for sample in report.samples):
            continue
        data = (root / "garments" / f"{sample_id}.jpg").read_bytes()
        cleaned = clean_garment(data, remover)
        if cleaned.jpeg is not None:
            (root / "results" / f"{sample_id}-cleaned.jpg").write_bytes(cleaned.jpeg)
        report.samples.append(Sample(id=sample_id, sha256=hashlib.sha256(data).hexdigest(), quality=cleaned.report))
        report.save()
        logger.info("%s 整理品質 %s，分數 %s", sample_id, cleaned.report.ok_to_submit, cleaned.report.score)


async def account(settings: Settings, pacer: RequestPacer) -> int:
    """免費查帳；不把回應原文與 key 記入輸出。"""
    if settings.clothsy_api_key is None:
        raise ValueError("Missing API key")
    async with httpx.AsyncClient(
        timeout=75,
        headers={"Authorization": f"Bearer {settings.clothsy_api_key.get_secret_value()}"},
        event_hooks={"request": [pacer.wait]},
    ) as client:
        response = await client.get(f"{settings.clothsy_base_url}/account")
        response.raise_for_status()
        body = TypeAdapter(dict[str, int | str]).validate_python(response.json())
        credits = body.get("credits")
        if not isinstance(credits, int):
            raise ValueError("Invalid account credits")
        return credits


KNOWN_REJECTIONS = {"GARMENT_REJECTED", "PERSON_PHOTO_REJECTED", "IMAGE_REJECTED", "INVALID_REQUEST"}


async def submit_once(
    settings: Settings,
    ledger: LiveQuotaLedger,
    pacer: RequestPacer,
    attempt: Attempt,
    person: bytes,
    garment: bytes,
    title: str,
    destination: Path,
) -> None:
    """送出一次付費試穿並把結果寫進 attempt；已知拒絕記錄後回傳，其他錯誤往上拋讓整輪停止。

    呼叫端必須先把 attempt 存進報告，才算保留了這次額度。
    """
    cache_key = compute_tryon_key(person, garment, title, attempt.variant)
    client = TimedLiveClient(settings, ledger, request_hook=pacer.wait)
    started = time.monotonic()
    try:
        person_id = await client.upload_image(person, "image/jpeg")
        garment_id = await client.upload_image(garment, "image/jpeg")
        result = await run_tryon(
            client,
            TryonRequest(person_id, garment_id, title, attempt.variant),
            idempotency_key_for(cache_key),
            poll_interval=settings.clothsy_poll_interval_seconds,
            max_wait=settings.clothsy_max_wait_seconds,
        )
        attempt.latency_ms = round((time.monotonic() - started) * 1000, 1)
        if result.result_url is None:
            raise ValueError("Missing result URL")
        await save_result(result.result_url, destination)
        attempt.status = "success"
    except Exception as exc:
        attempt.status = "failed"
        attempt.failure = type(exc).__name__
        code = getattr(exc, "code", None)
        if code in KNOWN_REJECTIONS:
            attempt.failure += f":{code}"
        else:
            raise
    finally:
        attempt.http = client.http_log
        await client.aclose()
    logger.info("%s %s %s", attempt.id, attempt.variant, attempt.status)


async def execute(root: Path, ids: list[str], report: Report, settings: Settings) -> None:
    """單線實跑；422 不重試，未知錯誤停止本輪，已知拒絕記錄後繼續。"""
    ledger = LiveQuotaLedger(settings.live_credit_db_path, settings.live_credit_hard_cap)
    if ledger.status().pending:
        raise ValueError("Pending ledger entries require reconciliation")
    person = prepare_photo_for_upload((root.parent / "synthetic" / "person-01-living-room.jpg").read_bytes())
    pacer = RequestPacer()
    current = await account(settings, pacer)
    if report.account_before is None:
        report.account_before = current
    report.save()
    try:
        for sample_id in ids:
            sample = next(item for item in report.samples if item.id == sample_id)
            if not sample.quality.ok_to_submit:
                continue
            for variant in ("original", "cleaned"):
                if any(item.id == sample_id and item.variant == variant for item in report.attempts):
                    continue
                if len(report.attempts) >= MAX_ATTEMPTS:
                    raise ValueError("Experiment attempt cap reached")
                garment_path = (
                    root / "garments" / f"{sample_id}.jpg"
                    if variant == "original"
                    else root / "results" / f"{sample_id}-cleaned.jpg"
                )
                garment = (
                    prepare_photo_for_upload(garment_path.read_bytes())
                    if variant == "original"
                    else garment_path.read_bytes()
                )
                attempt = Attempt(id=sample_id, variant=variant)
                # NOTE: 在任何 HTTP 前保留本輪筆數；中斷不自動重送，避免重複扣款。
                report.attempts.append(attempt)
                report.save()
                try:
                    await submit_once(
                        settings,
                        ledger,
                        pacer,
                        attempt,
                        person,
                        garment,
                        f"AB {sample_id}",
                        root / "results" / f"{sample_id}-{variant}-tryon.jpg",
                    )
                finally:
                    report.save()
    finally:
        report.account_after = await account(settings, pacer)
        report.save()
        logger.info(
            "帳戶額度 %s → %s；本機帳本 %s", report.account_before, report.account_after, asdict(ledger.status())
        )


def main() -> None:
    """預設僅整理；只有明確給 --live 才花額度。"""
    parser = argparse.ArgumentParser(description="離線衣服 A/B 實驗")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--ids", nargs="+", required=True)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    root = external_directory(args.root)
    ids: list[str] = args.ids
    if any(not sample_id.startswith("pexels-") or not sample_id.removeprefix("pexels-").isdigit() for sample_id in ids):
        raise ValueError("Only reviewed numeric Pexels source IDs are accepted")
    root.joinpath("results").mkdir(parents=True, exist_ok=True)
    report = (
        Report.model_validate_json(REPORT.read_text(encoding="utf-8"))
        if REPORT.exists()
        else Report(started=datetime.now(UTC).isoformat())
    )
    prepare(root, ids, report)
    if args.live:
        asyncio.run(execute(root, ids, report, Settings()))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    main()
