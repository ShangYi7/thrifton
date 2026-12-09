"""啟動立即清理，之後持續刪除過期試穿結果；沒有流量也會執行。"""

from __future__ import annotations

import asyncio
import logging

from app.storage import TryonCache

logger = logging.getLogger("thrifton.retention")


async def cleanup_loop(cache: TryonCache, interval: float) -> None:
    while True:
        await asyncio.sleep(interval)
        try:
            # NOTE: 提前一個排程週期清除，避免正常運作時超過 24 小時保存承諾。
            await asyncio.to_thread(cache.purge_expired, interval)
        except Exception:
            logger.exception("Scheduled result cleanup failed; retrying next interval")
