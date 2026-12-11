"""僅供本機操作的 live 額度查詢與既有工作對帳，不建立新試穿。"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
from dataclasses import asdict

from app.clothsy import LiveClothsyClient
from app.config import Settings
from app.live_quota import LiveQuotaLedger

logger = logging.getLogger(__name__)


async def reconcile(settings: Settings, ledger: LiveQuotaLedger) -> None:
    """只查詢已記錄 id 的 pending 工作；沒有 id 的不確定支出保守保留。"""
    if not settings.clothsy_api_key or not settings.clothsy_api_key.get_secret_value().strip():
        raise ValueError("CLOTHSY_API_KEY is required")
    client = LiveClothsyClient(settings.clothsy_api_key.get_secret_value(), settings.clothsy_base_url, ledger=ledger)
    try:
        for job_id in ledger.pending_jobs():
            await client.get_tryon(job_id)
    finally:
        await client.aclose()


def main() -> None:
    parser = argparse.ArgumentParser(description="查詢本機 live 硬上限餘額（不等於 Clothsy 帳戶餘額）")
    parser.add_argument("--reconcile", action="store_true", help="連線查詢已知工作，不花試穿額度")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    settings = Settings()
    ledger = LiveQuotaLedger(settings.live_credit_db_path, settings.live_credit_hard_cap)
    if args.reconcile:
        try:
            asyncio.run(reconcile(settings, ledger))
        except Exception as exc:
            # NOTE: 不輸出例外內容、URL 或 HTTP request，避免帳號資訊與憑證落入終端紀錄。
            logger.error("對帳未完成：%s", type(exc).__name__)
            raise SystemExit(1) from None
    status = ledger.status()
    logger.info(json.dumps({**asdict(status), "remaining": status.remaining}, ensure_ascii=False))


if __name__ == "__main__":
    main()
