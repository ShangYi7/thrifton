"""衣服照片整理流程：分割 → 完整性把關 → 固定尺寸白底商品照 → JPEG < 4MB。"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from app.imaging.background import GarmentSegmenter, Segmentation
from app.imaging.integrity import integrity_checks, measure
from app.imaging.io import (
    CLOTHSY_MAX_BYTES,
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
# 上架照：固定 3:4 白底畫布，衣服等比縮放後置中，四周至少留白 8%
CATALOG_SIZE = (1200, 1600)
CATALOG_MARGIN = 0.08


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


def clean_garment(data: bytes, segmenter: GarmentSegmenter) -> CleanedGarment:
    """整理一張衣服照片並產生品質報告。

    Args:
        data: 原始上傳檔案位元組。
        segmenter: 衣服分割引擎；有衣服模型時會加做完整性檢查。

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

    segmentation = segmenter.segment(work)
    alpha = segmentation.cutout
    if alpha.shape != (work_h, work_w):  # 防禦：引擎回傳尺寸不同時對齊
        alpha = np.asarray(Image.fromarray(alpha).resize(work.size, Image.Resampling.BILINEAR))

    mask = clean_mask(alpha)
    comps, labels = significant_components(mask)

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
                check_single_garment(0),
                *_integrity_checks(segmentation, mask.astype(bool)),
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
    # 柔邊 alpha 可能差一兩個像素才碰到邊，留 2px 容差
    touching = sum([x0 <= 2, y0 <= 2, x1 >= work_w - 2, y1 >= work_h - 2])

    gray = cv2.cvtColor(np.asarray(work.convert("RGB")), cv2.COLOR_RGB2GRAY)
    blur_var = laplacian_variance(gray[y0:y1, x0:x1], keep[y0:y1, x0:x1])

    garment_long_edge_orig = round(max(x1 - x0, y1 - y0) * to_original)
    checks = [
        check_blur(blur_var),
        check_garment_resolution(garment_long_edge_orig),
        check_coverage(garment_area / (work_w * work_h)),
        check_framing(touching),
        *_garment_checks(segmentation, keep, len(comps)),
    ]
    report = QualityReport.from_checks(checks)

    # 保留去背引擎的柔邊 alpha，但只留在重要區域內（去掉零星雜點）
    soft_alpha = np.where(keep, alpha, 0).astype(np.uint8)

    rgb_crop = Image.fromarray(np.asarray(work.convert("RGB"))[y0:y1, x0:x1])
    alpha_crop = Image.fromarray(soft_alpha[y0:y1, x0:x1], mode="L")
    final = compose_catalog(rgb_crop, alpha_crop)
    jpeg, quality = encode_jpeg_under(final, CLOTHSY_MAX_BYTES)
    return CleanedGarment(jpeg, final.width, final.height, quality, orig_w, orig_h, report)


def compose_catalog(rgb: Image.Image, alpha: Image.Image) -> Image.Image:
    """把切出的衣服放進固定尺寸白底畫布：等比縮放、置中、統一留白。

    Args:
        rgb: 衣服外框範圍內的 RGB。
        alpha: 同尺寸的柔邊 alpha。

    Returns:
        CATALOG_SIZE 的 RGB 圖片。
    """
    canvas_w, canvas_h = CATALOG_SIZE
    box_w, box_h = canvas_w * (1 - 2 * CATALOG_MARGIN), canvas_h * (1 - 2 * CATALOG_MARGIN)
    # NOTE: 小衣服也放大到同一個框，讓同一個賣場的商品照大小一致；解析度不足由 resolution 檢查把關。
    scale = min(box_w / rgb.width, box_h / rgb.height)
    size = (max(1, round(rgb.width * scale)), max(1, round(rgb.height * scale)))
    rgb = rgb.resize(size, Image.Resampling.LANCZOS)
    alpha = alpha.resize(size, Image.Resampling.LANCZOS)
    canvas = Image.new("RGB", CATALOG_SIZE, (255, 255, 255))
    canvas.paste(rgb, ((canvas_w - size[0]) // 2, (canvas_h - size[1]) // 2), mask=alpha)
    return canvas


def _integrity_checks(segmentation: Segmentation, kept: np.ndarray) -> list[QualityCheck]:
    """有衣服模型時才做完整性檢查；kept 為實際保留的切出區域。"""
    if segmentation.garment is None or segmentation.salient is None:
        return []
    metrics = measure(kept, segmentation.garment, segmentation.salient, segmentation.class_areas)
    return integrity_checks(metrics)


def _garment_checks(segmentation: Segmentation, kept: np.ndarray, components: int) -> list[QualityCheck]:
    """件數檢查加完整性檢查。衣服模型認出上衣＋下身等多個類別時，也算多件衣服。"""
    if segmentation.garment is None or segmentation.salient is None:
        return [check_single_garment(components)]
    metrics = measure(kept, segmentation.garment, segmentation.salient, segmentation.class_areas)
    return [check_single_garment(max(components, metrics.garment_classes)), *integrity_checks(metrics)]
