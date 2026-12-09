"""刊登資料存取與業務規則；原始人物照永不寫入資料庫。"""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass

from fastapi import HTTPException
from pydantic import BaseModel, Field, field_validator

from app.imaging import BackgroundRemover, clean_garment, prepare_photo_for_upload
from app.storage import Database


class ListingFields(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    size: str = Field(min_length=1, max_length=32)
    price_cents: int = Field(ge=1, le=100_000_000)

    @field_validator("title", "size")
    @classmethod
    def trim_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be blank.")
        return value


@dataclass(frozen=True)
class Listing:
    id: str
    owner: str
    title: str
    size: str
    price_cents: int
    original: bytes
    cleaned: bytes
    created_at: float


class ListingRepository:
    def __init__(self, db: Database) -> None:
        self.db = db
        with db.connect() as conn:
            conn.execute("""CREATE TABLE IF NOT EXISTS listings (
                id TEXT PRIMARY KEY, owner TEXT NOT NULL, title TEXT NOT NULL,
                size TEXT NOT NULL, price_cents INTEGER NOT NULL,
                original BLOB NOT NULL, cleaned BLOB NOT NULL, created_at REAL NOT NULL)""")

    def add(self, listing: Listing) -> None:
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO listings VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    listing.id,
                    listing.owner,
                    listing.title,
                    listing.size,
                    listing.price_cents,
                    listing.original,
                    listing.cleaned,
                    listing.created_at,
                ),
            )

    def get(self, listing_id: str) -> Listing | None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM listings WHERE id = ?", (listing_id,)).fetchone()
        return Listing(*row) if row else None

    def page(self, offset: int, limit: int) -> tuple[list[Listing], int]:
        with self.db.connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM listings").fetchone()[0])
            rows = conn.execute(
                "SELECT * FROM listings ORDER BY created_at DESC, id LIMIT ? OFFSET ?", (limit, offset)
            ).fetchall()
        return [Listing(*row) for row in rows], total

    def delete(self, listing_id: str) -> None:
        with self.db.connect() as conn:
            conn.execute("DELETE FROM listings WHERE id = ?", (listing_id,))


class ListingService:
    def __init__(self, repository: ListingRepository, remover: BackgroundRemover) -> None:
        self.repository = repository
        self.remover = remover

    def publish(self, fields: ListingFields, raw: bytes, owner: str) -> Listing:
        # NOTE: 不信任瀏覽器傳來的整理圖，後端重做品質檢查並保留可追溯的原圖。
        result = clean_garment(raw, self.remover)
        if not result.report.ok_to_submit or result.jpeg is None:
            raise HTTPException(422, "The garment needs a clearer photo. Retake it with all edges visible.")
        listing = Listing(
            uuid.uuid4().hex,
            owner,
            fields.title,
            fields.size,
            fields.price_cents,
            prepare_photo_for_upload(raw),
            result.jpeg,
            time.time(),
        )
        self.repository.add(listing)
        return listing

    def get(self, listing_id: str) -> Listing:
        listing = self.repository.get(listing_id)
        if listing is None:
            raise HTTPException(404, "This listing is no longer available. Browse another piece.")
        return listing

    def page(self, offset: int, limit: int) -> tuple[list[Listing], int]:
        return self.repository.page(offset, limit)

    def delete(self, listing_id: str, owner: str) -> None:
        listing = self.get(listing_id)
        if listing.owner != owner:
            raise HTTPException(403, "Only the seller who published this piece can remove it.")
        self.repository.delete(listing_id)
