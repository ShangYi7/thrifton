"""SQLite 快取與額度帳本。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.storage import (
    CachedTryon,
    Database,
    QuotaExceededError,
    QuotaLedger,
    TryonCache,
    compute_cache_key,
    idempotency_key_for,
)


@pytest.fixture
def db(tmp_path: Path) -> Database:
    return Database(str(tmp_path / "t.db"))


def _entry(created_at: float) -> CachedTryon:
    return CachedTryon("job1", None, b"jpeg", "image/jpeg", 1234, created_at)


def test_cache_key_is_deterministic_and_input_sensitive() -> None:
    k = compute_cache_key(b"person", b"garment", "Blue shirt")
    assert k == compute_cache_key(b"person", b"garment", "Blue shirt")
    # 前後空白不影響
    assert k == compute_cache_key(b"person", b"garment", "  Blue shirt ")
    assert k != compute_cache_key(b"person", b"garment", "Red shirt")
    assert k != compute_cache_key(b"person2", b"garment", "Blue shirt")
    assert k != compute_cache_key(b"person", b"garment2", "Blue shirt")
    # 邊界混淆：內容串接相同但切法不同，key 也要不同
    assert compute_cache_key(b"ab", b"c", None) != compute_cache_key(b"a", b"bc", None)


def test_idempotency_key_derives_from_cache_key() -> None:
    k = compute_cache_key(b"p", b"g", None)
    assert idempotency_key_for(k) == idempotency_key_for(k)
    assert idempotency_key_for(k).startswith("thrifton-")


def test_cache_roundtrip_and_ttl_expiry(db: Database) -> None:
    now = [1000.0]
    cache = TryonCache(db, ttl_seconds=60, clock=lambda: now[0])
    cache.put("k", _entry(created_at=1000.0))
    hit = cache.get("k")
    assert hit is not None and hit.result_image == b"jpeg"

    now[0] = 1061.0
    assert cache.get("k") is None


def test_quota_total_limit(db: Database) -> None:
    quota = QuotaLedger(db, total_limit=2, session_limit=10)
    quota.reserve("a", "k1")
    quota.reserve("b", "k2")
    with pytest.raises(QuotaExceededError) as exc:
        quota.reserve("c", "k3")
    assert exc.value.scope == "total"


def test_quota_session_limit(db: Database) -> None:
    quota = QuotaLedger(db, total_limit=10, session_limit=1)
    quota.reserve("a", "k1")
    with pytest.raises(QuotaExceededError) as exc:
        quota.reserve("a", "k2")
    assert exc.value.scope == "session"
    # 其他 session 不受影響
    quota.reserve("b", "k3")


def test_quota_release_returns_credit(db: Database) -> None:
    quota = QuotaLedger(db, total_limit=1, session_limit=1)
    rid = quota.reserve("a", "k1")
    quota.release(rid)
    assert quota.status("a").total_used == 0
    rid = quota.reserve("a", "k1")
    quota.commit(rid)
    s = quota.status("a")
    assert (s.total_used, s.session_used) == (1, 1)


def test_zero_limit_blocks_everything(db: Database) -> None:
    quota = QuotaLedger(db, total_limit=0, session_limit=5)
    with pytest.raises(QuotaExceededError):
        quota.reserve("a", "k")
