"""試穿前把關：用合成遮罩重現 A/B 中出現的失敗型態（不需要模型）。"""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from app.imaging import CATALOG_SIZE, QualityReport, Segmentation, clean_garment
from app.imaging.integrity import integrity_checks, measure
from tests.conftest import make_garment_photo, make_plain_photo

H, W = 400, 300


def _rect(y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
    mask = np.zeros((H, W), bool)
    mask[y0:y1, x0:x1] = True
    return mask


GARMENT = _rect(80, 360, 60, 240)


def _statuses(cutout: np.ndarray, garment: np.ndarray, salient: np.ndarray) -> dict[str, tuple[str, str]]:
    checks = integrity_checks(measure(cutout, garment, salient))
    return {c.id: (c.status, c.advice) for c in checks}


def test_clean_garment_passes_every_integrity_check() -> None:
    result = _statuses(GARMENT, GARMENT, GARMENT)
    assert {status for status, _ in result.values()} == {"pass"}


def test_erased_garment_body_fails() -> None:
    # 12944791：舊去背只留下領口，衣身被刪
    cutout = _rect(80, 160, 60, 240)
    status, advice = _statuses(cutout, GARMENT, cutout)["garment_intact"]
    assert status == "fail"
    assert "erase" in advice


def test_hanger_left_in_cutout_fails_with_hanger_advice() -> None:
    # 14459666／8788679：細長衣架被一起切出
    garment = _rect(150, 360, 60, 240)
    # 橫桿＋掛鉤＋兩側斜臂，寬 4px
    hanger = _rect(100, 104, 0, 300) | _rect(60, 150, 148, 152) | _rect(104, 150, 20, 24) | _rect(104, 150, 276, 280)
    cutout = garment | hanger
    status, advice = _statuses(cutout, garment, cutout)["no_extras"]
    assert status == "fail"
    assert "hanger" in advice.lower()


def test_hanger_crossing_garment_fails_even_when_removed() -> None:
    # 衣服模型把衣架挖掉了，但衣架橫過衣服內部，試穿會變成肩帶或缺口
    rod = _rect(150, 160, 60, 240)
    garment = GARMENT & ~rod
    status, advice = _statuses(garment, garment, GARMENT | rod)["no_extras"]
    assert status == "fail"
    assert "crosses" in advice


def test_prop_blob_in_cutout_fails_with_prop_advice() -> None:
    # 34156905：棉花球被一起切出
    prop = _rect(10, 70, 250, 300)
    cutout = GARMENT | prop
    status, advice = _statuses(cutout, GARMENT, cutout)["no_extras"]
    assert status == "fail"
    assert "props" in advice


def test_object_touching_garment_warns() -> None:
    stem = _rect(200, 210, 240, 270)
    status, _ = _statuses(GARMENT, GARMENT, GARMENT | stem)["no_extras"]
    assert status == "warn"


def test_hanger_hook_above_garment_is_ignored() -> None:
    hook = _rect(60, 80, 140, 160)
    status, _ = _statuses(GARMENT, GARMENT, GARMENT | hook)["no_extras"]
    assert status == "pass"


def test_fabric_like_background_fails_outline() -> None:
    # 27631694／37073368：窗簾或床單被衣服模型當成衣服，但不是畫面主體
    curtain = _rect(0, 400, 0, 120)
    status, advice = _statuses(GARMENT | curtain, GARMENT | curtain, GARMENT)["garment_outline"]
    assert status == "fail"
    assert "bunched" in advice


def test_unrecognized_garment_fails() -> None:
    tiny = _rect(0, 5, 0, 5)
    result = _statuses(GARMENT, tiny, GARMENT)
    assert result["garment_recognized"][0] == "fail"
    # 其他量測建立在雜訊上，不給可能誤導的衣架／輪廓建議
    assert set(result) == {"garment_recognized"}


class FakeSegmenter:
    """回傳固定遮罩；遮罩以 0–1 比例座標描述，套到任何輸入尺寸。"""

    def __init__(
        self,
        cutout: tuple[float, float, float, float],
        garment: list[tuple[float, float, float, float]],
        salient: tuple[float, float, float, float],
        classes: tuple[int, ...] | None = None,
    ) -> None:
        self.boxes = (cutout, garment, salient)
        self.classes = classes

    @staticmethod
    def _mask(size: tuple[int, int], *boxes: tuple[float, float, float, float]) -> np.ndarray:
        w, h = size
        mask = np.zeros((h, w), bool)
        for x0, y0, x1, y1 in boxes:
            mask[round(y0 * h) : round(y1 * h), round(x0 * w) : round(x1 * w)] = True
        return mask

    def segment(self, img: Image.Image) -> Segmentation:
        cutout, garment, salient = self.boxes
        g_masks = [self._mask(img.size, box) for box in garment]
        return Segmentation(
            cutout=self._mask(img.size, cutout).astype(np.uint8) * 255,
            salient=self._mask(img.size, salient),
            garment=np.any(g_masks, axis=0),
            class_areas=self.classes if self.classes is not None else tuple(int(m.sum()) for m in g_masks),
        )


def _check(report: QualityReport, check_id: str) -> str:
    return next(c.status for c in report.checks if c.id == check_id)


def test_erased_body_can_no_longer_score_100() -> None:
    # A/B 12944791 的回歸：照片本身清楚、單件、佔比足夠，但切出來只剩衣服上半部
    photo = make_garment_photo()
    segmenter = FakeSegmenter(
        cutout=(0.2, 0.2, 0.8, 0.45), garment=[(0.2, 0.2, 0.8, 0.8)], salient=(0.2, 0.2, 0.8, 0.45)
    )
    report = clean_garment(photo, segmenter).report
    assert _check(report, "garment_intact") == "fail"
    assert not report.ok_to_submit
    assert report.score <= 40


def test_two_garment_classes_count_as_two_garments() -> None:
    photo = make_garment_photo()
    segmenter = FakeSegmenter(
        cutout=(0.2, 0.1, 0.8, 0.9),
        garment=[(0.2, 0.1, 0.8, 0.5), (0.2, 0.5, 0.8, 0.9)],
        salient=(0.2, 0.1, 0.8, 0.9),
    )
    report = clean_garment(photo, segmenter).report
    single = next(c for c in report.checks if c.id == "single_garment")
    assert (single.status, single.value) == ("fail", 2)


def test_threshold_engine_skips_model_checks(garment_photo: bytes) -> None:
    from app.imaging import ThresholdRemover

    ids = {c.id for c in clean_garment(garment_photo, ThresholdRemover()).report.checks}
    assert "garment_intact" not in ids


@pytest.mark.parametrize("box", [(0.3, 0.1, 0.7, 0.9), (0.05, 0.4, 0.95, 0.6)])
def test_catalog_photo_is_fixed_size_centered_with_white_margin(box: tuple[float, float, float, float]) -> None:
    # 整張深色雜訊圖：切出的矩形邊界就是衣服邊界
    photo = make_plain_photo(size=(1200, 1600))
    segmenter = FakeSegmenter(cutout=box, garment=[box], salient=box)
    result = clean_garment(photo, segmenter)
    assert result.jpeg is not None
    img = Image.open(io.BytesIO(result.jpeg)).convert("L")
    assert img.size == CATALOG_SIZE
    arr = np.asarray(img)
    dark = np.argwhere(arr < 230)
    (top, left), (bottom, right) = dark.min(axis=0), dark.max(axis=0)
    w, h = CATALOG_SIZE
    # 置中：左右、上下留白差距在幾個像素內
    assert abs(left - (w - 1 - right)) <= 4
    assert abs(top - (h - 1 - bottom)) <= 4
    # 統一留白：至少 8%，而且衣服撐到其中一個方向的框
    assert left >= w * 0.08 - 2 and top >= h * 0.08 - 2
    assert min(left - w * 0.08, top - h * 0.08) <= 3
