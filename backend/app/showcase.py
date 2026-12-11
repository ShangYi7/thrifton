"""離線唯讀展示：重播已記錄的 A/B 與把關結果，不建立試穿、不花額度。

資料夾由營運方用 SHOWCASE_DIR 指定（放在 repo 外，由 scripts/build_showcase.py 產生），
瀏覽器只能用 manifest 裡出現過的編號加固定種類取圖，不能傳任意路徑。
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ValidationError

ImageKind = Literal["original", "catalog", "tryon-original", "tryon-cleaned", "tryon-pivot"]
ITEM_ID = re.compile(r"^pexels-\d{1,12}$")
MANIFEST = "manifest.json"


class ShowcaseCheck(BaseModel):
    id: str
    label: str
    status: Literal["pass", "warn", "fail"]
    advice: str


class ShowcaseScores(BaseModel):
    """A/B 主觀評分（滿分 8），verdict 為英文短句。"""

    original: int
    cleaned: int
    verdict: str


class ShowcasePivot(BaseModel):
    """轉向後重測：blocked 代表把關攔下、沒有送出；submitted 才有分數。"""

    status: Literal["blocked", "submitted", "not_retested"]
    score: int | None = None
    verdict: str | None = None


class ShowcaseItem(BaseModel):
    id: str
    author: str
    source_url: str
    gate: Literal["pass", "retake"]
    score: int
    checks: list[ShowcaseCheck]
    ab: ShowcaseScores
    pivot: ShowcasePivot
    note: str
    images: list[ImageKind]


class Showcase(BaseModel):
    generated: str
    license: str
    items: list[ShowcaseItem]


class ShowcaseStore:
    """讀取營運方指定的展示資料夾；未設定時 configured 為 False。"""

    def __init__(self, directory: str | None) -> None:
        self.directory = Path(directory).resolve() if directory else None

    @property
    def configured(self) -> bool:
        return self.directory is not None

    def load(self) -> Showcase:
        """讀 manifest。

        Raises:
            HTTPException: 未設定（404）或 manifest 損毀（503）。
        """
        if self.directory is None:
            raise HTTPException(404, "The offline showcase is not configured on this server.")
        try:
            return Showcase.model_validate_json((self.directory / MANIFEST).read_text(encoding="utf-8"))
        except (OSError, ValidationError) as exc:
            raise HTTPException(
                503, "The offline showcase data could not be read. Ask the operator to rebuild it."
            ) from exc

    def image(self, item_id: str, kind: ImageKind) -> bytes:
        """讀一張展示圖；編號與種類都必須在 manifest 裡。

        Raises:
            HTTPException: 編號格式不符或不存在（404）。
        """
        if not ITEM_ID.fullmatch(item_id):
            raise HTTPException(404, "This showcase image does not exist.")
        item = next((entry for entry in self.load().items if entry.id == item_id), None)
        if item is None or kind not in item.images or self.directory is None:
            raise HTTPException(404, "This showcase image does not exist.")
        path = (self.directory / item_id / f"{kind}.jpg").resolve()
        # NOTE: 編號已用白名單格式驗證，這裡再防一次 junction／符號連結把路徑帶出資料夾。
        if not path.is_relative_to(self.directory):
            raise HTTPException(404, "This showcase image does not exist.")
        try:
            return path.read_bytes()
        except OSError as exc:
            raise HTTPException(404, "This showcase image does not exist.") from exc
