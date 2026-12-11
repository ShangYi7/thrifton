"""衣服完整性檢查（試穿前把關），只用一張去背遮罩，不需要衣服語意模型。

A/B 實驗發現：只看清晰度、解析度、佔比時，衣身被刪掉、留下衣架、把窗簾當衣服的照片仍拿 100 分。
這裡從遮罩的「形狀」與「信心」找三種會讓試穿出錯的情況：

- 輪廓不可靠：模型輸出的 alpha 有大量中間值（拿不定哪裡是前景），常見於低光、窗簾或床單等像布料的背景、
  皺成一團的衣服、被畫面切掉的衣服。
- 衣架橫過衣服：遮罩裡細長的部分（opening 後消失）落在衣服凸包（convex hull）內部。
- 道具：衣服以外、本身不細長的物件（棉花、植物、配件），夠大就請賣家移開再拍。

NOTE: 門檻來自 A/B 的 15 張圖庫照片，樣本很少，邊界也很窄（例如輪廓信心通過的最高值 0.087、
失敗的最低值 0.100），換一批照片很可能要重訂。這些是演算法常數，不開放給終端使用者調整。
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from app.imaging.quality import QualityCheck, Status

# alpha 介於這兩值之間視為「模型拿不定」
UNSURE_LOW = 40
UNSURE_HIGH = 215
# 拿不定的像素佔衣服面積的比例達此值就失敗；取 15 張中通過最高 0.087 與失敗最低 0.100 的中間
OUTLINE_UNSURE_FAIL = 0.095
# 細長判定的 opening kernel：衣服尺寸（面積開根號）的 4%
THIN_KERNEL_RATIO = 0.04
# 衣服凸包內細長結構面積 / 衣服面積
HANGER_CROSSING_FAIL = 0.01
# 衣服以外、非細長物件的面積 / 衣服面積
PROP_FAIL = 0.01


@dataclass(frozen=True)
class IntegrityMetrics:
    """供報告與調參用的量測值。unsure 為 None 代表引擎沒有提供信心值。"""

    unsure: float | None
    hanger_crossing: float
    props: float


def _hook_zone(cx: float, cy: float) -> bool:
    """衣服頂端置中的位置是衣架掛鉤，本來就會出現，不算道具。"""
    return cy < 0.05 and abs(cx - 0.5) < 0.25


def measure(alpha: np.ndarray, mask: np.ndarray, kept: np.ndarray, from_model: bool) -> IntegrityMetrics:
    """計算完整性量測值。

    Args:
        alpha: 去背引擎的柔邊 alpha（uint8）。
        mask: 清理後的二值遮罩（bool）。
        kept: 實際保留為衣服的區域（bool）。
        from_model: alpha 是否為模型機率。

    Returns:
        IntegrityMetrics。
    """
    area = int(kept.sum())
    if area == 0:
        return IntegrityMetrics(None, 0.0, 0.0)
    unsure = float(((alpha > UNSURE_LOW) & (alpha < UNSURE_HIGH)).sum()) / area if from_model else None

    k = max(3, int(np.sqrt(area) * THIN_KERNEL_RATIO) | 1)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    body = cv2.morphologyEx(mask.astype(np.uint8), cv2.MORPH_OPEN, kernel) > 0
    thin = mask & ~body

    points = cv2.findNonZero((body & kept).astype(np.uint8))
    hull = np.zeros(mask.shape, np.uint8)
    if points is not None:
        cv2.fillConvexPoly(hull, cv2.convexHull(points), 1)
    hanger_crossing = float((thin & (hull > 0)).sum()) / area

    ys, xs = np.nonzero(kept)
    gx0, gy0 = int(np.min(xs)), int(np.min(ys))
    gw, gh = max(1, int(np.max(xs)) - gx0), max(1, int(np.max(ys)) - gy0)
    n, _, stats, centroids = cv2.connectedComponentsWithStats((body & ~kept).astype(np.uint8), connectivity=8)
    props = 0
    for j in range(1, n):
        size = int(stats[j, cv2.CC_STAT_AREA])
        cx = (centroids[j][0] - gx0) / gw
        cy = (centroids[j][1] - gy0) / gh
        if size >= area * PROP_FAIL and not _hook_zone(cx, cy):
            props += size
    return IntegrityMetrics(unsure=unsure, hanger_crossing=hanger_crossing, props=props / area)


def integrity_checks(metrics: IntegrityMetrics) -> list[QualityCheck]:
    """把量測值轉成可行動的英文檢查。"""
    checks: list[QualityCheck] = []
    status: Status
    if metrics.unsure is not None:
        if metrics.unsure >= OUTLINE_UNSURE_FAIL:
            status = "fail"
            advice = (
                "We can't tell where the garment ends. This usually means low light, a fabric-like background "
                "(bedding, curtains, patterned walls), bunched-up cloth, or a piece cut off by the frame. "
                "Spread the garment out on a plain surface in even light, with the whole piece in frame."
            )
        else:
            status, advice = "pass", "The garment stands out clearly from the background."
        checks.append(
            QualityCheck(
                id="garment_outline",
                label="Clear outline",
                status=status,
                value=round(metrics.unsure, 3),
                threshold=OUTLINE_UNSURE_FAIL,
                advice=advice,
            )
        )

    if metrics.hanger_crossing >= HANGER_CROSSING_FAIL:
        status, value, threshold = "fail", metrics.hanger_crossing, HANGER_CROSSING_FAIL
        advice = (
            "A hanger or rail crosses the garment and could turn into a strap or a line in the try-on. "
            "Take the piece off the hanger and lay it flat, or hang it so nothing passes in front of it."
        )
    elif metrics.props >= PROP_FAIL:
        status, value, threshold = "fail", metrics.props, PROP_FAIL
        advice = (
            "Other objects are in the photo next to the garment and may end up in the try-on. "
            "Move props, plants and accessories out of the frame and retake."
        )
    else:
        status, value, threshold = "pass", max(metrics.hanger_crossing, metrics.props), PROP_FAIL
        advice = "No hangers or props in the way."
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
