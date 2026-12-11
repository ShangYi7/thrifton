"""本機 live 額度帳本：不確定的工作持續占額，避免逾時後超額呼叫。"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from app.storage import QuotaExceededError


@dataclass(frozen=True)
class LiveQuotaStatus:
    used: int
    pending: int
    refunded: int
    hard_cap: int

    @property
    def remaining(self) -> int:
        return max(0, self.hard_cap - self.used - self.pending)


class LiveQuotaLedger:
    """與 mock/session 額度分開，跨程序用 SQLite 原子保留額度。

    NOTE: pending 包含已建立、網路結果不明及程序中斷的工作，不能因本機逾時當成退款。
    同一冪等鍵重送會沿用同一列；禁止人工刪帳或換 DB 來重設硬上限。
    """

    def __init__(self, path: str, hard_cap: int) -> None:
        if hard_cap < 0:
            raise ValueError("hard_cap must be nonnegative")
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self.hard_cap = hard_cap
        with sqlite3.connect(path) as conn:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS live_credits ("
                "key TEXT PRIMARY KEY, job_id TEXT UNIQUE, "
                "status TEXT NOT NULL CHECK(status IN ('pending','used','refunded')))"
            )

    def reserve(self, key: str) -> bool:
        with sqlite3.connect(self.path, timeout=10) as conn:
            conn.execute("BEGIN IMMEDIATE")
            existing = conn.execute("SELECT status FROM live_credits WHERE key = ?", (key,)).fetchone()
            if existing and existing[0] != "refunded":
                return False
            count = conn.execute("SELECT COUNT(*) FROM live_credits WHERE status != 'refunded'").fetchone()[0]
            if count >= self.hard_cap:
                raise QuotaExceededError("total")
            conn.execute(
                "INSERT INTO live_credits (key, status) VALUES (?, 'pending') "
                "ON CONFLICT(key) DO UPDATE SET status = 'pending'",
                (key,),
            )
        return True

    def job_for(self, key: str) -> str | None:
        """重送既有工作時改查詢，避免上游冪等期限過後再次建立並扣款。"""
        with sqlite3.connect(self.path) as conn:
            row = conn.execute("SELECT job_id FROM live_credits WHERE key = ?", (key,)).fetchone()
        return str(row[0]) if row and row[0] is not None else None

    def is_used(self, key: str) -> bool:
        with sqlite3.connect(self.path) as conn:
            row = conn.execute("SELECT 1 FROM live_credits WHERE key = ? AND status = 'used'", (key,)).fetchone()
        return row is not None

    def observe(self, key: str | None, job_id: str, status: str) -> None:
        state = {"succeeded": "used", "failed": "refunded"}.get(status, "pending")
        with sqlite3.connect(self.path, timeout=10) as conn:
            if key is not None:
                conn.execute("UPDATE live_credits SET job_id = ?, status = ? WHERE key = ?", (job_id, state, key))
            else:
                conn.execute("UPDATE live_credits SET status = ? WHERE job_id = ?", (state, job_id))

    def reject(self, key: str) -> None:
        """只在建立端點明確拒絕且沒有工作時釋放；保留其他不明狀態。"""
        with sqlite3.connect(self.path, timeout=10) as conn:
            conn.execute("UPDATE live_credits SET status = 'refunded' WHERE key = ? AND job_id IS NULL", (key,))

    def status(self) -> LiveQuotaStatus:
        with sqlite3.connect(self.path) as conn:
            counts = dict(conn.execute("SELECT status, COUNT(*) FROM live_credits GROUP BY status").fetchall())
        return LiveQuotaStatus(
            counts.get("used", 0), counts.get("pending", 0), counts.get("refunded", 0), self.hard_cap
        )

    def pending_jobs(self) -> list[str]:
        with sqlite3.connect(self.path) as conn:
            return [
                row[0]
                for row in conn.execute(
                    "SELECT job_id FROM live_credits WHERE status = 'pending' AND job_id IS NOT NULL"
                )
            ]
