"""送出試穿前的品質檢查（不花額度）。

每項檢查都回傳 status（pass / warn / fail）、量測值、門檻，以及一句英文建議。
門檻是依實際手機照片抓的經驗值，屬於演算法常數，不開放給終端使用者調整。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

import cv2
import numpy as np
from pydantic import BaseModel

Status = Literal["pass", "warn", "fail"]

# 模糊度：Laplacian variance（在衣服內部、統一縮到長邊 1000px 後計算）
BLUR_FAIL = 40.0
BLUR_WARN = 100.0
BLUR_NORMALIZE_EDGE = 1000

# 解析度：衣服本身在原圖中的長邊像素
GARMENT_RES_FAIL = 400
GARMENT_RES_WARN = 800
# 人物照：整張照片長邊
PERSON_RES_FAIL = 512
PERSON_RES_WARN = 1024

# 衣服佔畫面比例
COVERAGE_FAIL = 0.05
COVERAGE_WARN = 0.15

# 分數上限：有失敗項目時最高 40 分（建議重拍），只有警告時最高 89 分
SCORE_FAIL_CAP = 40
SCORE_WARN_CAP = 89

# 連通區域：小於整張 1% 或小於最大區域 20% 的視為雜訊（衣架、標籤、灰塵）
COMPONENT_MIN_IMAGE_FRACTION = 0.01
COMPONENT_MIN_RELATIVE = 0.20


class QualityCheck(BaseModel):
    """單項檢查結果。"""

    id: str
    label: str
    status: Status
    value: float | None = None
    threshold: float | None = None
    advice: str


class QualityReport(BaseModel):
    """整份品質報告。ok_to_submit 為 False 時前端應擋下送出。"""

    checks: list[QualityCheck]
    score: int
    ok_to_submit: bool

    @classmethod
    def from_checks(cls, checks: list[QualityCheck]) -> QualityReport:
        weights = {"pass": 1.0, "warn": 0.5, "fail": 0.0}
        score = round(100 * sum(weights[c.status] for c in checks) / len(checks)) if checks else 0
        # NOTE: 任何一項失敗都代表會浪費一次試穿額度，分數不能因其他項目都通過而看起來很高
        # （A/B 中衣身被刪的照片曾拿 100 分）。失敗封頂 SCORE_FAIL_CAP，只有警告封頂 SCORE_WARN_CAP。
        if any(c.status == "fail" for c in checks):
            score = min(score, SCORE_FAIL_CAP)
        elif any(c.status == "warn" for c in checks):
            score = min(score, SCORE_WARN_CAP)
        return cls(checks=checks, score=score, ok_to_submit=all(c.status != "fail" for c in checks))


@dataclass(frozen=True)
class Component:
    """遮罩中的一個連通區域。bbox 為 (x, y, w, h)。"""

    label: int
    area: int
    bbox: tuple[int, int, int, int]


def clean_mask(alpha: np.ndarray) -> np.ndarray:
    """alpha → 二值遮罩，並用 morphology 去掉細小雜點與填補小洞。"""
    mask: np.ndarray = (alpha > 127).astype(np.uint8)
    k = max(3, (min(mask.shape) // 200) | 1)  # 奇數 kernel，隨解析度縮放
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    return mask


def significant_components(mask: np.ndarray) -> tuple[list[Component], np.ndarray]:
    """找出夠大的連通區域，回傳 (區域清單（大到小）, label 圖)。"""
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    comps = [
        Component(
            label=i,
            area=int(stats[i, cv2.CC_STAT_AREA]),
            bbox=(
                int(stats[i, cv2.CC_STAT_LEFT]),
                int(stats[i, cv2.CC_STAT_TOP]),
                int(stats[i, cv2.CC_STAT_WIDTH]),
                int(stats[i, cv2.CC_STAT_HEIGHT]),
            ),
        )
        for i in range(1, n)
    ]
    if not comps:
        return [], labels
    comps.sort(key=lambda c: c.area, reverse=True)
    min_area = max(mask.size * COMPONENT_MIN_IMAGE_FRACTION, comps[0].area * COMPONENT_MIN_RELATIVE)
    return [c for c in comps if c.area >= min_area], labels


def laplacian_variance(gray: np.ndarray, region: np.ndarray | None = None) -> float:
    """計算 Laplacian variance；region 給定時只算遮罩內部（先侵蝕，避開衣服邊緣的高對比）。"""
    h, w = gray.shape
    scale = BLUR_NORMALIZE_EDGE / max(h, w)
    if scale != 1.0:
        size = (max(1, round(w * scale)), max(1, round(h * scale)))
        gray = cv2.resize(gray, size, interpolation=cv2.INTER_AREA)
        if region is not None:
            region = cv2.resize(region.astype(np.uint8), size, interpolation=cv2.INTER_NEAREST)
    lap = cv2.Laplacian(gray, cv2.CV_64F)
    if region is not None:
        inner = cv2.erode(region.astype(np.uint8), np.ones((9, 9), np.uint8))
        values = lap[inner > 0]
        if values.size >= 100:
            return float(values.var())
    return float(lap.var())


def check_blur(variance: float) -> QualityCheck:
    if variance < BLUR_FAIL:
        status: Status = "fail"
        advice = "The photo is blurry. Hold the phone steady, tap to focus on the garment and shoot in brighter light."
    elif variance < BLUR_WARN:
        status = "warn"
        advice = "The photo is slightly soft. Try again with steadier hands or more light for sharper fabric detail."
    else:
        status = "pass"
        advice = "Sharp enough. Fabric detail is clear."
    return QualityCheck(
        id="blur", label="Sharpness", status=status, value=round(variance, 1), threshold=BLUR_WARN, advice=advice
    )


def check_garment_resolution(long_edge_px: int) -> QualityCheck:
    if long_edge_px < GARMENT_RES_FAIL:
        status: Status = "fail"
        advice = "The garment is too small in pixels. Move closer or use the main camera instead of zoom."
    elif long_edge_px < GARMENT_RES_WARN:
        status = "warn"
        advice = "Resolution is low. Move closer so the garment fills more of the frame."
    else:
        status = "pass"
        advice = "Resolution is good."
    return QualityCheck(
        id="resolution",
        label="Resolution",
        status=status,
        value=float(long_edge_px),
        threshold=float(GARMENT_RES_WARN),
        advice=advice,
    )


def check_coverage(fraction: float) -> QualityCheck:
    if fraction < COVERAGE_FAIL:
        status: Status = "fail"
        advice = "The garment fills too little of the photo. Move closer so it takes up most of the frame."
    elif fraction < COVERAGE_WARN:
        status = "warn"
        advice = "The garment looks small in the frame. Step closer and leave only a little margin around it."
    else:
        status = "pass"
        advice = "The garment fills the frame well."
    return QualityCheck(
        id="coverage",
        label="Garment coverage",
        status=status,
        value=round(fraction, 3),
        threshold=COVERAGE_WARN,
        advice=advice,
    )


def check_framing(touching_edges: int) -> QualityCheck:
    """衣服碰到 2 個以上的畫面邊緣代表被切掉（試穿會猜不到衣長袖長）；碰到 1 邊先提醒。"""
    if touching_edges >= 2:
        status: Status = "fail"
        advice = (
            "The garment is cut off by the edge of the photo, so the try-on would have to guess its length "
            "and sleeves. Step back so the whole piece, including sleeves and hem, is visible."
        )
    elif touching_edges == 1:
        status = "warn"
        advice = "The garment touches one edge of the photo. Leave a small margin on every side if you can."
    else:
        status = "pass"
        advice = "The whole garment is in frame."
    return QualityCheck(
        id="framing", label="Framing", status=status, value=float(touching_edges), threshold=2.0, advice=advice
    )


def check_single_garment(count: int) -> QualityCheck:
    if count == 0:
        status: Status = "fail"
        advice = "We couldn't find a garment. Lay it flat or hang it against a plain, contrasting background."
    elif count > 1:
        status = "fail"
        advice = f"We found {count} separate items. Photograph one garment at a time for the best try-on."
    else:
        status = "pass"
        advice = "One garment detected."
    return QualityCheck(
        id="single_garment",
        label="Single garment",
        status=status,
        value=float(count),
        threshold=1.0,
        advice=advice,
    )


def check_person_resolution(long_edge_px: int) -> QualityCheck:
    if long_edge_px < PERSON_RES_FAIL:
        status: Status = "fail"
        advice = "The photo is too small. Use your phone's main camera at full resolution."
    elif long_edge_px < PERSON_RES_WARN:
        status = "warn"
        advice = "Resolution is low. A full-resolution photo gives a more accurate fit."
    else:
        status = "pass"
        advice = "Resolution is good."
    return QualityCheck(
        id="resolution",
        label="Resolution",
        status=status,
        value=float(long_edge_px),
        threshold=float(PERSON_RES_WARN),
        advice=advice,
    )


def check_person_count(count: int) -> QualityCheck:
    if count == 0:
        status: Status = "fail"
        advice = "We couldn't find a person. Stand facing the camera in good light against a plain background."
    elif count > 1:
        status = "fail"
        advice = "More than one person is in the photo. Retake it with only you in the frame."
    else:
        status = "pass"
        advice = "One person detected."
    return QualityCheck(
        id="person_count", label="One person", status=status, value=float(count), threshold=1.0, advice=advice
    )


def check_full_body(visible_fraction: float | None) -> QualityCheck:
    """visible_fraction：頭到腳踝的關鍵點中，可見且在畫面內的比例。None 表示沒有人可評估。"""
    if visible_fraction is None:
        return QualityCheck(
            id="full_body",
            label="Full body",
            status="fail",
            advice="Step back until your whole body, head to feet, is in the frame, facing the camera.",
        )
    if visible_fraction < 1.0:
        status: Status = "fail"
        advice = "Your full body isn't visible. Step back so your head and both feet are in the frame."
    else:
        status = "pass"
        advice = "Full body is visible."
    return QualityCheck(
        id="full_body",
        label="Full body",
        status=status,
        value=round(visible_fraction, 2),
        threshold=1.0,
        advice=advice,
    )
