"""衣服完整性檢查（試穿前把關）：比對「衣服分割模型」與「顯著物件模型」兩張遮罩。

A/B 實驗發現：只看清晰度、解析度、佔比時，衣身被刪掉、留下衣架、把窗簾當衣服的照片仍拿 100 分。
這裡的檢查都是純 numpy，輸入是三張同尺寸的 bool 遮罩，方便用合成遮罩做單元測試：

- cutout：實際要切出來當商品照的區域
- garment：衣服語意分割模型認為是衣服的像素
- salient：通用去背模型認為「畫面主體」的像素（衣服＋衣架＋道具都會被算進來）

門檻是以 15 張 A/B 圖庫照片定出的經驗值（樣本少，可能過擬合），屬於演算法常數，不開放給終端使用者。
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from app.imaging.quality import QualityCheck, Status

# 衣服模型找到的衣服面積低於畫面這個比例，視為「認不出衣服」
GARMENT_MIN_FRACTION = 0.02
# 衣服模型的衣服像素，至少要有這個比例落在主體上；太低代表背景圖案、牆面陰影或床單被當成衣服。
# 15 張中正常照片都 ≥ 0.99，失敗案例為 0.24–0.72。
OUTLINE_AGREEMENT_FAIL = 0.85
# 切出來的區域至少要涵蓋衣服的這個比例；太低代表衣身被刪
INTACT_FAIL = 0.85
# 切出來的區域中，非衣服的像素比例上限（衣架、掛桿、道具）
NON_GARMENT_FAIL = 0.04
NON_GARMENT_WARN = 0.01
# 貼著衣服的非衣服物件（不在頂端衣架掛鉤位置），面積佔衣服的比例達此值就提醒
TOUCHING_OBJECT_WARN = 0.005
# 橫越衣服輪廓內部的細長非衣服結構（衣架斜桿），佔衣服面積的上限
HANGER_CROSSING_FAIL = 0.01
# 細長判定：開運算（opening）後消失的比例 ≥ 此值即視為桿狀
THIN_RATIO = 0.6
# 第二個衣服類別（上衣／下身／連身）面積佔衣服的比例超過此值，視為多件衣服
SECOND_CLASS_RELATIVE = 0.2


@dataclass(frozen=True)
class IntegrityMetrics:
    """供報告與調參用的量測值（0–1）。"""

    garment_fraction: float
    outline_agreement: float
    intact: float
    non_garment: float
    non_garment_thin: bool
    hanger_crossing: float
    touching_objects: float
    garment_classes: int


def _thin_part(mask: np.ndarray, scale: float) -> np.ndarray:
    """回傳遮罩中細長的部分：用約為衣服尺寸 3% 的圓形 kernel 做 opening 後消失的像素。"""
    k = max(3, int(scale * 0.03) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    opened = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, kernel)
    thin: np.ndarray = mask & (opened == 0)
    return thin


def _touching_objects(extra: np.ndarray, garment: np.ndarray, reach: int) -> int:
    """貼著衣服的非衣服物件面積；排除衣服頂端置中的衣架掛鉤（衣服模型本來就會把它去掉）。"""
    ys, xs = np.nonzero(garment)
    gx0, gy0 = int(xs.min()), int(ys.min())
    gw, gh = max(1, int(xs.max()) - gx0), max(1, int(ys.max()) - gy0)
    near = cv2.dilate(garment.astype(np.uint8), np.ones((reach, reach), np.uint8)) > 0
    min_area = int(garment.sum()) * TOUCHING_OBJECT_WARN
    n, labels, stats, centroids = cv2.connectedComponentsWithStats(extra.astype(np.uint8), connectivity=8)
    total = 0
    for k in range(1, n):
        area = int(stats[k, cv2.CC_STAT_AREA])
        if area < min_area or not (near & (labels == k)).any():
            continue
        cx = (centroids[k][0] - gx0) / gw
        cy = (centroids[k][1] - gy0) / gh
        if cy < 0.05 and abs(cx - 0.5) < 0.25:
            continue
        total += area
    return total


def measure(
    cutout: np.ndarray,
    garment: np.ndarray,
    salient: np.ndarray,
    class_areas: tuple[int, ...] = (),
) -> IntegrityMetrics:
    """計算完整性量測值。

    Args:
        cutout: 要切出的區域（bool）。
        garment: 衣服模型遮罩（bool）。
        salient: 顯著物件遮罩（bool）。
        class_areas: 衣服模型各類別（上衣／下身／連身）的像素數，用來判斷多件衣服。

    Returns:
        IntegrityMetrics。
    """
    total = garment.size
    g_area = int(garment.sum())
    if g_area == 0:
        return IntegrityMetrics(0.0, 0.0, 0.0, 1.0 if cutout.any() else 0.0, False, 0.0, 0.0, 0)

    scale = float(np.sqrt(g_area))
    # 衣服邊緣兩個模型本來就差幾個像素，先把衣服遮罩擴張一點再算「非衣服」
    pad = max(3, int(scale * 0.02) | 1)
    near_garment = cv2.dilate(garment.astype(np.uint8), np.ones((pad, pad), np.uint8)) > 0

    outline_agreement = float((garment & salient).sum()) / g_area
    intact = float((cutout & garment).sum()) / g_area

    extra = cutout & ~near_garment
    c_area = max(1, int(cutout.sum()))
    non_garment = float(extra.sum()) / c_area
    non_garment_thin = bool(extra.any()) and float(_thin_part(extra, scale).sum()) / max(1, int(extra.sum())) >= (
        THIN_RATIO
    )

    # 衣架斜桿：主體中不是衣服、細長、而且落在衣服凸包（convex hull）內部的像素
    points = cv2.findNonZero(garment.astype(np.uint8))
    hull = np.zeros(garment.shape, np.uint8)
    cv2.fillConvexPoly(hull, cv2.convexHull(points), 1)
    rod = _thin_part(salient & ~near_garment, scale) & (hull > 0)
    hanger_crossing = float(rod.sum()) / g_area

    touching_objects = _touching_objects(salient & ~near_garment, garment, pad * 3) / g_area

    min_class = max(total * GARMENT_MIN_FRACTION, g_area * SECOND_CLASS_RELATIVE)
    garment_classes = sum(1 for area in class_areas if area >= min_class)
    return IntegrityMetrics(
        garment_fraction=g_area / total,
        outline_agreement=outline_agreement,
        intact=intact,
        non_garment=non_garment,
        non_garment_thin=non_garment_thin,
        hanger_crossing=hanger_crossing,
        touching_objects=touching_objects,
        garment_classes=garment_classes,
    )


def integrity_checks(metrics: IntegrityMetrics) -> list[QualityCheck]:
    """把量測值轉成四項可行動的英文檢查。"""
    checks: list[QualityCheck] = []

    if metrics.garment_fraction < GARMENT_MIN_FRACTION:
        status: Status = "fail"
        advice = (
            "We can't recognize a garment shape here. Lay it flat or hang it so the collar, sleeves and hem "
            "are clearly visible, against a plain background in even light."
        )
    else:
        status, advice = "pass", "The garment model recognizes clothing in this photo."
    checks.append(
        QualityCheck(
            id="garment_recognized",
            label="Garment recognized",
            status=status,
            value=round(metrics.garment_fraction, 3),
            threshold=GARMENT_MIN_FRACTION,
            advice=advice,
        )
    )

    if status == "fail":
        # NOTE: 認不出衣服時，輪廓、刪除與衣架的量測都建立在雜訊上，提示只會誤導賣家。
        return checks
    recognized = True
    if recognized and metrics.outline_agreement < OUTLINE_AGREEMENT_FAIL:
        status = "fail"
        advice = (
            "The garment outline is unclear: fabric-like background (bedding, curtains, patterned walls) "
            "or bunched-up cloth blends into the piece. Spread the garment out on a plain surface, "
            "keep other textiles out of frame, and include the whole piece."
        )
    else:
        status, advice = "pass", "The garment stands out clearly from the background."
    checks.append(
        QualityCheck(
            id="garment_outline",
            label="Clear outline",
            status=status,
            value=round(metrics.outline_agreement, 2),
            threshold=OUTLINE_AGREEMENT_FAIL,
            advice=advice,
        )
    )

    if recognized and metrics.intact < INTACT_FAIL:
        status = "fail"
        advice = (
            "Cleanup would erase part of the garment body. Photograph it against a plain background "
            "that contrasts with the fabric, with the whole piece in frame."
        )
    else:
        status, advice = "pass", "The whole garment is kept in the cutout."
    checks.append(
        QualityCheck(
            id="garment_intact",
            label="Nothing erased",
            status=status,
            value=round(metrics.intact, 2),
            threshold=INTACT_FAIL,
            advice=advice,
        )
    )

    if metrics.hanger_crossing >= HANGER_CROSSING_FAIL:
        status = "fail"
        advice = (
            "A hanger or rail crosses the garment and could turn into a strap or a gap in the try-on. "
            "Take the piece off the hanger and lay it flat, or hang it so nothing passes in front of it."
        )
        value = metrics.hanger_crossing
        threshold = HANGER_CROSSING_FAIL
    elif metrics.non_garment >= NON_GARMENT_FAIL:
        status = "fail"
        advice = (
            "A hanger or rail would be cut out along with the garment. Take the piece off the hanger "
            "or photograph it flat."
            if metrics.non_garment_thin
            else "Objects next to the garment would be cut out with it. Move props, plants and other "
            "items out of the frame."
        )
        value = metrics.non_garment
        threshold = NON_GARMENT_FAIL
    elif metrics.non_garment >= NON_GARMENT_WARN or metrics.touching_objects >= TOUCHING_OBJECT_WARN:
        status = "warn"
        advice = (
            "Something is touching the garment (a prop, stand, rail or hanger) and may show up in the try-on. "
            "Check the listing photo; if it does, move the object away and retake."
        )
        value = max(metrics.non_garment, metrics.touching_objects)
        threshold = NON_GARMENT_WARN
    else:
        status, advice = "pass", "No hangers or props in the cutout."
        value = max(metrics.non_garment, metrics.hanger_crossing)
        threshold = NON_GARMENT_FAIL
    checks.append(
        QualityCheck(
            id="no_extras",
            label="No hanger or props",
            status=status,
            value=round(value, 3),
            threshold=threshold,
            advice=advice,
        )
    )
    return checks
