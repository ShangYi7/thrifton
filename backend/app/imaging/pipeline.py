"""衣服照片整理流程：去背 → 輪廓裁切 → 白底 → 長邊 1600 → JPEG < 4MB。"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from app.imaging.background import BackgroundRemover
from app.imaging.io import (
    CLOTHSY_MAX_BYTES,
    TARGET_LONG_EDGE,
    decode_image,
    encode_jpeg_under,
    resize_long_edge,
)
from app.imaging.quality import (
    QualityCheck,
    QualityReport,
    check_blur,
    check_coverage,
    check_framing,
    check_garment_resolution,
    check_single_garment,
    clean_mask,
    laplacian_variance,
    significant_components,
)

# 去背前先把工作圖縮到這個長邊，控制記憶體與 CPU；輸出最多 1600，不需要更大
WORK_LONG_EDGE = 2048
# 裁切時在衣服外圍留白的比例（相對於衣服長邊）
CROP_PADDING = 0.06


@dataclass(frozen=True)
class CleanedGarment:
    """整理好的衣服照。jpeg 為 None 代表找不到衣服，report 會說明原因。"""

    jpeg: bytes | None
    width: int
    height: int
    jpeg_quality: int | None
    original_width: int
    original_height: int
    report: QualityReport


def clean_garment(data: bytes, remover: BackgroundRemover) -> CleanedGarment:
    """整理一張衣服照片並產生品質報告。

    Args:
        data: 原始上傳檔案位元組。
        remover: 去背引擎。

    Returns:
        CleanedGarment；找不到衣服時 jpeg 為 None，report.ok_to_submit 為 False。

    Raises:
        ImageDecodeError: 檔案不是可接受的圖片。
    """
    original = decode_image(data)
    orig_w, orig_h = original.size
    work = resize_long_edge(original, WORK_LONG_EDGE)
    work_w, work_h = work.size
    to_original = max(orig_w, orig_h) / max(work_w, work_h)

    rgba = remover.remove(work)
    if rgba.size != work.size:  # 防禦：引擎回傳尺寸不同時對齊
        rgba = rgba.resize(work.size, Image.Resampling.BILINEAR)
    alpha = np.asarray(rgba.convert("RGBA"))[..., 3]

    mask = clean_mask(alpha)
    comps, labels = significant_components(mask)

    single = check_single_garment(len(comps))
    if not comps:
        # NOTE: 找不到前景時仍維持完整報告結構，讓前端可以逐項顯示重拍建議。
        report = QualityReport.from_checks(
            [
                QualityCheck(
                    id="blur",
                    label="Sharpness",
                    status="fail",
                    advice="We couldn't assess garment detail; retake one garment against a contrasting background.",
                ),
                QualityCheck(
                    id="resolution",
                    label="Resolution",
                    status="fail",
                    advice="We couldn't measure the garment; move closer and photograph one clearly visible item.",
                ),
                check_coverage(0.0),
                QualityCheck(
                    id="framing",
                    label="Framing",
                    status="fail",
                    advice="We couldn't assess framing; include the whole garment with a small margin around it.",
                ),
                single,
            ]
        )
        return CleanedGarment(None, 0, 0, None, orig_w, orig_h, report)

    keep = np.isin(labels, [c.label for c in comps])
    garment_area = int(keep.sum())

    # 所有保留區域的聯集外框
    x0 = min(c.bbox[0] for c in comps)
    y0 = min(c.bbox[1] for c in comps)
    x1 = max(c.bbox[0] + c.bbox[2] for c in comps)
    y1 = max(c.bbox[1] + c.bbox[3] for c in comps)
    touching = sum([x0 <= 1, y0 <= 1, x1 >= work_w - 1, y1 >= work_h - 1])

    gray = cv2.cvtColor(np.asarray(work.convert("RGB")), cv2.COLOR_RGB2GRAY)
    blur_var = laplacian_variance(gray[y0:y1, x0:x1], keep[y0:y1, x0:x1])

    garment_long_edge_orig = round(max(x1 - x0, y1 - y0) * to_original)
    checks = [
        check_blur(blur_var),
        check_garment_resolution(garment_long_edge_orig),
        check_coverage(garment_area / (work_w * work_h)),
        check_framing(touching),
        single,
    ]
    report = QualityReport.from_checks(checks)

    # 保留去背引擎的柔邊 alpha，但只留在重要區域內（去掉零星雜點）
    soft_alpha = np.where(keep, alpha, 0).astype(np.uint8)

    pad = round(max(x1 - x0, y1 - y0) * CROP_PADDING)
    cx0, cy0 = max(0, x0 - pad), max(0, y0 - pad)
    cx1, cy1 = min(work_w, x1 + pad), min(work_h, y1 + pad)

    rgb_crop = Image.fromarray(np.asarray(work.convert("RGB"))[cy0:cy1, cx0:cx1])
    alpha_crop = Image.fromarray(soft_alpha[cy0:cy1, cx0:cx1], mode="L")
    white = Image.new("RGB", rgb_crop.size, (255, 255, 255))
    white.paste(rgb_crop, mask=alpha_crop)

    final = resize_long_edge(white, TARGET_LONG_EDGE)
    jpeg, quality = encode_jpeg_under(final, CLOTHSY_MAX_BYTES)
    return CleanedGarment(jpeg, final.width, final.height, quality, orig_w, orig_h, report)
