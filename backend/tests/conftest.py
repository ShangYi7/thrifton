"""測試共用：合成圖片產生器與假的偵測器。完全不使用真人照片。"""

from __future__ import annotations

import io
from collections.abc import Sequence

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFilter

from app.imaging import Landmark

BG = (232, 230, 226)


def _shirt_polygon(x: int, y: int, w: int, h: int) -> list[tuple[int, int]]:
    """簡化的 T-shirt 輪廓（含袖子），左上角 (x, y)，外框 w×h。"""
    return [
        (x + int(w * 0.30), y),
        (x + int(w * 0.70), y),
        (x + w, y + int(h * 0.20)),
        (x + int(w * 0.85), y + int(h * 0.35)),
        (x + int(w * 0.75), y + int(h * 0.28)),
        (x + int(w * 0.75), y + h),
        (x + int(w * 0.25), y + h),
        (x + int(w * 0.25), y + int(h * 0.28)),
        (x + int(w * 0.15), y + int(h * 0.35)),
        (x, y + int(h * 0.20)),
    ]


def _texture(size: tuple[int, int], seed: int = 0) -> Image.Image:
    """有細節的布料紋理（條紋 + 雜訊），讓清晰度檢查有東西可量。"""
    w, h = size
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:h, 0:w]
    stripes = ((xx // 6 + yy // 6) % 2) * 60
    noise = rng.integers(0, 50, size=(h, w))
    base = np.stack([30 + stripes + noise, 60 + noise, 140 + stripes // 2 + noise], axis=-1)
    return Image.fromarray(np.clip(base, 0, 255).astype(np.uint8), mode="RGB")


def make_garment_photo(
    size: tuple[int, int] = (1200, 1600),
    boxes: Sequence[tuple[int, int, int, int]] | None = None,
    blur_radius: float = 0.0,
    fmt: str = "JPEG",
) -> bytes:
    """在淺灰背景上畫一到多件合成 T-shirt。boxes 為 (x, y, w, h)。"""
    w, h = size
    if boxes is None:
        boxes = [(int(w * 0.15), int(h * 0.15), int(w * 0.7), int(h * 0.7))]
    img = Image.new("RGB", size, BG)
    tex = _texture(size)
    mask = Image.new("L", size, 0)
    draw = ImageDraw.Draw(mask)
    for box in boxes:
        draw.polygon(_shirt_polygon(*box), fill=255)
    img.paste(tex, mask=mask)
    if blur_radius:
        img = img.filter(ImageFilter.GaussianBlur(blur_radius))
    buf = io.BytesIO()
    img.save(buf, format=fmt, **({"quality": 95} if fmt == "JPEG" else {}))
    return buf.getvalue()


def make_plain_photo(size: tuple[int, int] = (800, 1000), color: tuple[int, int, int] = (90, 120, 150)) -> bytes:
    """純色合成「人物照」佔位圖：真正的人物判斷交給假的偵測器。"""
    rng = np.random.default_rng(1)
    arr = np.clip(np.array(color) + rng.integers(-40, 40, size=(size[1], size[0], 3)), 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="JPEG", quality=90)
    return buf.getvalue()


def full_body_pose(visible: float = 0.99, ankles_visible: bool = True) -> list[Landmark]:
    """33 個關鍵點的假 pose，全部在畫面內。"""
    lms = [Landmark(x=0.5, y=0.1 + i * 0.025, visibility=visible) for i in range(33)]
    if not ankles_visible:
        for idx in (27, 28):
            lms[idx] = Landmark(x=0.5, y=1.2, visibility=0.1)
    return lms


class FakePersonDetector:
    """回傳預先設定的 pose 清單。"""

    def __init__(self, poses: list[list[Landmark]] | None = None) -> None:
        self.poses = poses if poses is not None else [full_body_pose()]
        self.calls = 0

    def detect(self, img: Image.Image) -> list[list[Landmark]]:
        self.calls += 1
        return self.poses


@pytest.fixture
def garment_photo() -> bytes:
    return make_garment_photo()


@pytest.fixture
def person_photo() -> bytes:
    return make_plain_photo(size=(1200, 1600))
