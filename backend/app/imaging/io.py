"""圖片解碼／編碼工具：統一處理 EXIF 方向、格式白名單與 JPEG 大小上限。"""

from __future__ import annotations

import io

from PIL import Image, ImageOps, UnidentifiedImageError

# 防 decompression bomb：約 50MP 以上直接拒絕
MAX_DECODE_PIXELS = 50_000_000
Image.MAX_IMAGE_PIXELS = MAX_DECODE_PIXELS

ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}

# Clothsy 規定每張 ≤ 4MB；留一點餘裕給 multipart overhead
CLOTHSY_MAX_BYTES = 4 * 1024 * 1024
TARGET_LONG_EDGE = 1600


class ImageDecodeError(ValueError):
    """上傳的檔案不是可接受的圖片。message 為給使用者看的英文。"""


def decode_image(data: bytes) -> Image.Image:
    """解碼上傳圖片，套用 EXIF 旋轉，回傳 RGB 或 RGBA。

    Raises:
        ImageDecodeError: 空檔、格式不支援、損毀或像素數過大。
    """
    if not data:
        raise ImageDecodeError("The uploaded file is empty.")
    try:
        source = Image.open(io.BytesIO(data))
        fmt = source.format
        if source.width * source.height > MAX_DECODE_PIXELS:
            raise ImageDecodeError("The image is too large. Please upload a photo under 50 megapixels.")
        source.load()
    except Image.DecompressionBombError as exc:
        raise ImageDecodeError("The image is too large. Please upload a photo under 50 megapixels.") from exc
    except (UnidentifiedImageError, OSError) as exc:
        raise ImageDecodeError("We couldn't read this file. Please upload a JPEG, PNG or WebP photo.") from exc
    if fmt not in ALLOWED_FORMATS:
        raise ImageDecodeError("Unsupported format. Please upload a JPEG, PNG or WebP photo.")

    img = ImageOps.exif_transpose(source)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        return img.convert("RGBA")
    return img.convert("RGB")


def resize_long_edge(img: Image.Image, long_edge: int = TARGET_LONG_EDGE) -> Image.Image:
    """長邊超過 long_edge 才縮小；不放大，放大只會讓模型看到糊掉的細節。"""
    w, h = img.size
    current = max(w, h)
    if current <= long_edge:
        return img
    scale = long_edge / current
    return img.resize((max(1, round(w * scale)), max(1, round(h * scale))), Image.Resampling.LANCZOS)


def prepare_photo_for_upload(data: bytes) -> bytes:
    """把任何可接受的照片轉成 Clothsy 要的格式：轉正、長邊 ≤ 1600、JPEG < 4MB。

    Raises:
        ImageDecodeError: 檔案不是可接受的圖片。
    """
    img = decode_image(data)
    if img.mode == "RGBA":
        white = Image.new("RGB", img.size, (255, 255, 255))
        white.paste(img, mask=img.getchannel("A"))
        img = white
    jpeg, _ = encode_jpeg_under(resize_long_edge(img))
    return jpeg


def encode_jpeg_under(img: Image.Image, max_bytes: int = CLOTHSY_MAX_BYTES) -> tuple[bytes, int]:
    """把圖片編碼成 JPEG，品質由高往低試，直到小於 max_bytes。

    Returns:
        (jpeg_bytes, 使用的 quality)

    Raises:
        ValueError: 最低品質仍超過上限（長邊 1600 時實務上不會發生）。
    """
    rgb = img.convert("RGB")
    for quality in (92, 88, 84, 80, 75, 70, 60, 50):
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=quality, optimize=True, progressive=True)
        data = buf.getvalue()
        if len(data) < max_bytes:
            return data, quality
    raise ValueError("Could not compress image under the size limit")
