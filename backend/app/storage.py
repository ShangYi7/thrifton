"""SQLite 儲存層：試穿結果快取與額度帳本。

只存「hash」與試穿結果，不存原始人物照。試穿結果含有使用者樣貌，超過 TTL（預設 24h）就刪除。
"""

from __future__ import annotations

import hashlib
import sqlite3
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

Clock = Callable[[], float]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tryon_cache (
    key TEXT PRIMARY KEY,
    job_id TEXT NOT NULL,
    result_url TEXT,
    result_image BLOB,
    content_type TEXT,
    latency_ms INTEGER NOT NULL,
    created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS quota_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id TEXT NOT NULL,
    cache_key TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('reserved', 'used')),
    created_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_quota_session ON quota_usage(session_id);
"""


def compute_cache_key(person_image: bytes, garment_image: bytes, title: str | None) -> str:
    """hash(人物照 + 整理後的衣服照 + title)。各部分先各自 hash 再串接，避免邊界混淆。"""
    h = hashlib.sha256()
    h.update(hashlib.sha256(person_image).digest())
    h.update(hashlib.sha256(garment_image).digest())
    h.update((title or "").strip().encode("utf-8"))
    return h.hexdigest()


def idempotency_key_for(cache_key: str) -> str:
    """Idempotency-Key 從快取 key 推導：同一組輸入重送時，上游只會建立一次工作。"""
    return f"thrifton-{cache_key[:48]}"


def compute_tryon_key(
    person_image: bytes,
    garment_image: bytes,
    title: str | None,
    source_variant: Literal["original", "cleaned"] = "original",
) -> str:
    """共用產品與煙霧測試的輸入版本 hash，避免相同素材走兩條路被扣兩次。"""
    key = compute_cache_key(person_image, garment_image, title)
    return hashlib.sha256(f"{source_variant}:{key}".encode("ascii")).hexdigest()


class Database:
    """每次操作開一條短連線；SQLite 在 WAL 模式下對這種低流量服務足夠。"""

    def __init__(self, path: str) -> None:
        # 每次操作都重新連線，所以必須是實體檔案（:memory: 每條連線都是空的）
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript(_SCHEMA)
            conn.execute("PRAGMA journal_mode=WAL")

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        conn.execute("PRAGMA secure_delete=ON")
        try:
            yield conn
        finally:
            conn.close()


@dataclass(frozen=True)
class CachedTryon:
    job_id: str
    result_url: str | None
    result_image: bytes | None
    content_type: str | None
    latency_ms: int
    created_at: float


class TryonCache:
    def __init__(self, db: Database, ttl_seconds: float, clock: Clock = time.time) -> None:
        self._db = db
        self._ttl = ttl_seconds
        self._clock = clock

    def get(self, key: str) -> CachedTryon | None:
        self.purge_expired()
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT job_id, result_url, result_image, content_type, latency_ms, created_at "
                "FROM tryon_cache WHERE key = ?",
                (key,),
            ).fetchone()
        return CachedTryon(*row) if row else None

    def put(self, key: str, entry: CachedTryon) -> None:
        with self._db.connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO tryon_cache "
                "(key, job_id, result_url, result_image, content_type, latency_ms, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    entry.job_id,
                    entry.result_url,
                    entry.result_image,
                    entry.content_type,
                    entry.latency_ms,
                    entry.created_at,
                ),
            )

    def purge_expired(self, advance_seconds: float = 0) -> int:
        """刪掉超過 TTL 的結果，回傳刪除筆數。"""
        cutoff = self._clock() - self._ttl + advance_seconds
        with self._db.connect() as conn:
            cur = conn.execute("DELETE FROM tryon_cache WHERE created_at <= ?", (cutoff,))
            # NOTE: 清掉 WAL 中的已刪結果；不對離線備份或上游副本做無法證實的承諾。
            conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            return cur.rowcount


class QuotaExceededError(Exception):
    """額度用完。scope 說明是全站上限還是單一 session 上限。"""

    def __init__(self, scope: Literal["total", "session"]) -> None:
        self.scope = scope
        if scope == "total":
            msg = "The demo has used all of its try-on credits. You can still browse the pre-made demo gallery."
        else:
            msg = "You've reached the try-on limit for this session. Previously generated results are still available."
        super().__init__(msg)
        self.user_message = msg


@dataclass(frozen=True)
class QuotaStatus:
    total_used: int
    total_limit: int
    session_used: int
    session_limit: int


class QuotaLedger:
    """額度帳本：先 reserve，成功 commit，失敗 release（Clothsy 失敗會退額度，我們也退）。

    reserve 用 BEGIN IMMEDIATE 鎖住寫入，所以「檢查 + 寫入」是原子的，並發請求不會超賣。
    NOTE: process 在 reserve 後崩潰會留下 reserved 列並持續佔額度；這是刻意偏保守的取捨。
    """

    def __init__(self, db: Database, total_limit: int, session_limit: int, clock: Clock = time.time) -> None:
        self._db = db
        self.total_limit = total_limit
        self.session_limit = session_limit
        self._clock = clock

    def reserve(self, session_id: str, cache_key: str) -> int:
        with self._db.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                total = conn.execute("SELECT COUNT(*) FROM quota_usage").fetchone()[0]
                if total >= self.total_limit:
                    raise QuotaExceededError("total")
                mine = conn.execute("SELECT COUNT(*) FROM quota_usage WHERE session_id = ?", (session_id,)).fetchone()[
                    0
                ]
                if mine >= self.session_limit:
                    raise QuotaExceededError("session")
                cur = conn.execute(
                    "INSERT INTO quota_usage (session_id, cache_key, status, created_at) VALUES (?, ?, 'reserved', ?)",
                    (session_id, cache_key, self._clock()),
                )
                conn.execute("COMMIT")
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            assert cur.lastrowid is not None
            return cur.lastrowid

    def commit(self, reservation_id: int) -> None:
        with self._db.connect() as conn:
            conn.execute("UPDATE quota_usage SET status = 'used' WHERE id = ?", (reservation_id,))

    def release(self, reservation_id: int) -> None:
        with self._db.connect() as conn:
            conn.execute("DELETE FROM quota_usage WHERE id = ?", (reservation_id,))

    def status(self, session_id: str) -> QuotaStatus:
        with self._db.connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM quota_usage").fetchone()[0]
            mine = conn.execute("SELECT COUNT(*) FROM quota_usage WHERE session_id = ?", (session_id,)).fetchone()[0]
        return QuotaStatus(total, self.total_limit, mine, self.session_limit)
