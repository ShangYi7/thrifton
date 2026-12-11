"""轉向後重測：先跑試穿前把關，只把通過的上架照送 Clothsy；被攔下的記為省下 1 次額度。

圖片都在 repo 外（--root，與 A/B 相同的目錄結構），報告寫到 docs/pivot-measurements.json。
預設只跑把關、不花額度；明確給 --live 才送出。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

from app.config import PROJECT_ROOT, Settings
from app.imaging import GarmentSegmenter, QualityReport, RembgSegmenter, clean_garment, prepare_photo_for_upload
from app.live_quota import LiveQuotaLedger
from scripts.ab_experiment import Attempt, RequestPacer, account, external_directory, submit_once

logger = logging.getLogger(__name__)
# 主人指定：A/B 中原圖勝的 4 組＋兩邊都失敗的 2 組
DEFAULT_IDS = [
    "pexels-6046230",
    "pexels-27631694",
    "pexels-34156905",
    "pexels-12944791",
    "pexels-14459666",
    "pexels-37073368",
]
MAX_ATTEMPTS = 12
REPORT = PROJECT_ROOT / "docs" / "pivot-measurements.json"


class Decision(BaseModel):
    """把關結果；blocked 代表沒有送試穿。"""

    id: str
    sha256: str
    quality: QualityReport
    decision: Literal["blocked", "submitted"]


class PivotReport(BaseModel):
    """中斷也保留已嘗試筆數，避免重啟後重複扣款。"""

    started: str
    engine: str
    decisions: list[Decision] = []
    attempts: list[Attempt] = []
    account_before: int | None = None
    account_after: int | None = None

    def save(self) -> None:
        """以替換檔案保存，避免半份 JSON 讓重啟誤判額度。"""
        temporary = REPORT.with_suffix(".tmp")
        temporary.write_text(self.model_dump_json(indent=2), encoding="utf-8")
        temporary.replace(REPORT)


def gate(root: Path, ids: list[str], report: PivotReport, segmenter: GarmentSegmenter) -> None:
    """跑把關並輸出上架照；已有決定的照片不重算，避免結果在送出前後被改寫。"""
    output = root / "pivot"
    output.mkdir(exist_ok=True)
    for sample_id in ids:
        if any(item.id == sample_id for item in report.decisions):
            continue
        data = (root / "garments" / f"{sample_id}.jpg").read_bytes()
        cleaned = clean_garment(data, segmenter)
        if cleaned.jpeg is not None:
            (output / f"{sample_id}-catalog.jpg").write_bytes(cleaned.jpeg)
        passed = cleaned.report.ok_to_submit and cleaned.jpeg is not None
        report.decisions.append(
            Decision(
                id=sample_id,
                sha256=hashlib.sha256(data).hexdigest(),
                quality=cleaned.report,
                decision="submitted" if passed else "blocked",
            )
        )
        report.save()
        logger.info("%s 把關 %s，分數 %s", sample_id, "通過" if passed else "攔下", cleaned.report.score)


async def execute(root: Path, report: PivotReport, settings: Settings) -> None:
    """只送把關通過的照片；422 記錄後繼續，未知錯誤停止本輪。"""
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
        for decision in report.decisions:
            if decision.decision != "submitted" or any(item.id == decision.id for item in report.attempts):
                continue
            if len(report.attempts) >= MAX_ATTEMPTS:
                raise ValueError("Retest attempt cap reached")
            garment = (root / "pivot" / f"{decision.id}-catalog.jpg").read_bytes()
            attempt = Attempt(id=decision.id, variant="cleaned")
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
                    f"Pivot {decision.id}",
                    root / "pivot" / f"{decision.id}-catalog-tryon.jpg",
                )
            finally:
                report.save()
    finally:
        report.account_after = await account(settings, pacer)
        report.save()


def main() -> None:
    """預設只跑把關；只有明確給 --live 才花額度。"""
    parser = argparse.ArgumentParser(description="轉向後的把關與重測")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--ids", nargs="+", default=DEFAULT_IDS)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    root = external_directory(args.root)
    ids: list[str] = args.ids
    if any(not sample_id.startswith("pexels-") or not sample_id.removeprefix("pexels-").isdigit() for sample_id in ids):
        raise ValueError("Only reviewed numeric Pexels source IDs are accepted")
    settings = Settings()
    report = (
        PivotReport.model_validate_json(REPORT.read_text(encoding="utf-8"))
        if REPORT.exists()
        else PivotReport(started=datetime.now(UTC).isoformat(), engine="cloth_seg")
    )
    gate(root, ids, report, RembgSegmenter("cloth_seg", settings.rembg_home))
    if args.live:
        asyncio.run(execute(root, report, settings))


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    main()
