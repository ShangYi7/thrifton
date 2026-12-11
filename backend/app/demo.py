"""自行繪製的合成圖庫，無真人、外部素材或 API 呼叫。"""

from __future__ import annotations

import hashlib
import io
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
from PIL import Image, ImageDraw

from app.imaging.person import Landmark, PersonDetector

if TYPE_CHECKING:
    from app.listings import ListingService

# CC0 合成示範商品清單；由 scripts.seed_demo 與容器空資料庫自動播種共用，只維護一套資料。
DEMO_LISTINGS: tuple[tuple[str, str, tuple[int, int, int], str, int], ...] = (
    ("forest", "Forest stripe everyday tee", (40, 82, 65), "M", 2400),
    ("clay", "Clay stripe weekend tee", (155, 78, 53), "S", 1800),
    ("indigo", "Indigo stripe easy tee", (51, 67, 121), "L", 2800),
)


def garment_image(color: tuple[int, int, int] = (40, 82, 65)) -> bytes:
    image = Image.new("RGB", (1000, 1300), (232, 230, 226))
    mask = Image.new("L", image.size)
    draw = ImageDraw.Draw(mask)
    draw.polygon(
        [
            (340, 200),
            (660, 200),
            (850, 380),
            (740, 510),
            (680, 450),
            (680, 1050),
            (320, 1050),
            (320, 450),
            (260, 510),
            (150, 380),
        ],
        fill=255,
    )
    rng = np.random.default_rng(8)
    noise = rng.integers(-23, 24, (1300, 1000, 1))
    texture = np.clip(np.array(color) + noise, 0, 255).astype(np.uint8)
    image.paste(Image.fromarray(texture), mask=mask)
    pen = ImageDraw.Draw(image)
    pen.arc((410, 155, 590, 295), 0, 180, fill=(205, 203, 188), width=14)
    for y in range(470, 1000, 85):
        pen.line((337, y, 662, y), fill=tuple(min(255, c + 35) for c in color), width=6)
    return _jpeg(image)


def mannequin_image() -> bytes:
    image = Image.new("RGB", (900, 1300), (231, 229, 218))
    pen = ImageDraw.Draw(image)
    pen.ellipse((370, 80, 530, 250), fill=(159, 166, 149), outline=(50, 75, 59), width=4)
    pen.polygon(
        [
            (340, 280),
            (560, 280),
            (700, 610),
            (640, 650),
            (540, 430),
            (560, 740),
            (520, 1170),
            (460, 1170),
            (450, 790),
            (430, 1170),
            (370, 1170),
            (340, 740),
            (360, 430),
            (260, 650),
            (200, 610),
        ],
        fill=(159, 166, 149),
        outline=(50, 75, 59),
        width=4,
    )
    # NOTE: 固定合成紋理讓模糊檢查有訊號；這不是模型對真人的驗收資料。
    rng = np.random.default_rng(42)
    array = np.asarray(image).astype(np.int16) + rng.integers(-12, 13, (1300, 900, 1))
    image = Image.fromarray(np.clip(array, 0, 255).astype(np.uint8))
    ImageDraw.Draw(image).text((30, 30), "SYNTHETIC MANNEQUIN / MOCK ONLY", fill=(30, 50, 40))
    return _jpeg(image)


def _jpeg(image: Image.Image) -> bytes:
    stream = io.BytesIO()
    image.save(stream, "JPEG", quality=94)
    return stream.getvalue()


class DemoAwareDetector:
    """只在 mock 辨認完全相同的合成人偶；其他圖仍交給 MediaPipe。"""

    def __init__(self, real_detector: PersonDetector) -> None:
        self.real_detector = real_detector
        from app.imaging.io import decode_image

        self.signature = hashlib.sha256(decode_image(mannequin_image()).tobytes()).digest()

    def detect(self, img: Image.Image) -> list[list[Landmark]]:
        if hashlib.sha256(img.convert("RGB").tobytes()).digest() == self.signature:
            return [[Landmark(x=0.5, y=0.1 + index * 0.025, visibility=1) for index in range(33)]]
        return self.real_detector.detect(img)


def seed_demo_listings(service: ListingService, *, public_dir: Path | None = None) -> int:
    """建立三件 CC0 合成衣服刊登；已存在相同標題則略過，回傳新增筆數。"""
    from app.listings import ListingFields

    if public_dir is not None:
        public_dir.mkdir(parents=True, exist_ok=True)
    existing, _ = service.page(0, 48)
    titles = {item.title for item in existing}
    created = 0
    for name, title, color, size, cents in DEMO_LISTINGS:
        raw = garment_image(color)
        if public_dir is not None:
            (public_dir / f"{name}-original.jpg").write_bytes(raw)
        if title not in titles:
            service.publish(ListingFields(title=title, size=size, price_cents=cents), raw, "demo-seed")
            created += 1
    if public_dir is not None:
        (public_dir / "synthetic-mannequin.jpg").write_bytes(mannequin_image())
    return created
