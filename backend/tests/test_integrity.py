"""試穿前把關：用合成遮罩重現 A/B 中出現的失敗型態（不需要模型）。"""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from app.imaging import CATALOG_SIZE, QualityReport, Segmentation, ThresholdRemover, clean_garment
from app.imaging.integrity import OUTLINE_UNSURE_FAIL, integrity_checks, measure
from tests.conftest import make_garment_photo, make_plain_photo

H, W = 400, 300


def _rect(y0: int, y1: int, x0: int, x1: int) -> np.ndarray:
    mask = np.zeros((H, W), bool)
    mask[y0:y1, x0:x1] = True
    return mask


GARMENT = _rect(80, 360, 60, 240)


def _alpha(mask: np.ndarray) -> np.ndarray:
    return mask.astype(np.uint8) * 255


def _statuses(
    mask: np.ndarray, kept: np.ndarray | None = None, alpha: np.ndarray | None = None, from_model: bool = True
) -> dict[str, tuple[str, str]]:
    kept = mask if kept is None else kept
    alpha = _alpha(mask) if alpha is None else alpha
    checks = integrity_checks(measure(alpha, mask, kept, from_model))
    return {c.id: (c.status, c.advice) for c in checks}


def test_clean_garment_passes_every_integrity_check() -> None:
    result = _statuses(GARMENT)
    assert set(result) == {"garment_outline", "no_extras"}
    assert {status for status, _ in result.values()} == {"pass"}


def test_uncertain_outline_fails() -> None:
    # 27631694／37073368／12944791：低光或像布料的背景，模型 alpha 大量落在中間值
    alpha = _alpha(GARMENT)
    alpha[80:140, 60:240] = 128  # 約 21% 的衣服面積拿不定
    status, advice = _statuses(GARMENT, alpha=alpha)["garment_outline"]
    assert status == "fail"
    assert "plain surface" in advice


def test_soft_edges_alone_do_not_fail_outline() -> None:
    # 正常照片的柔邊只有一兩個像素寬，不能被當成拿不定
    alpha = _alpha(GARMENT)
    edge = GARMENT & ~_rect(82, 358, 62, 238)
    alpha[edge] = 128
    assert _statuses(GARMENT, alpha=alpha)["garment_outline"][0] == "pass"


def test_hanger_crossing_garment_fails_with_hanger_advice() -> None:
    # 14459666：細衣架從兩條肩帶之間橫過，落在衣服輪廓範圍內，試穿會變成多出來的線條
    garment = _rect(200, 360, 60, 240) | _rect(120, 200, 60, 90) | _rect(120, 200, 210, 240)
    rod = _rect(150, 155, 20, 280)
    mask = garment | rod
    status, advice = _statuses(mask)["no_extras"]
    assert status == "fail"
    assert "hanger" in advice.lower()


def test_hanger_hook_above_garment_is_ignored() -> None:
    # 掛鉤在衣服頂端中央、凸包外面：本來就會出現，不算衣架橫過
    hook = _rect(60, 80, 148, 152)
    assert _statuses(GARMENT | hook)["no_extras"][0] == "pass"


def test_separate_prop_fails_with_prop_advice() -> None:
    # 34156905：棉花球在衣服旁邊，沒被算成衣服但留在畫面裡
    prop = _rect(10, 70, 250, 300)
    status, advice = _statuses(GARMENT | prop, kept=GARMENT)["no_extras"]
    assert status == "fail"
    assert "props" in advice


def test_small_specks_are_not_props() -> None:
    speck = _rect(10, 14, 280, 284)
    assert _statuses(GARMENT | speck, kept=GARMENT)["no_extras"][0] == "pass"


def test_threshold_alpha_has_no_outline_check() -> None:
    # 純色門檻法的 alpha 不是機率，不能拿來判斷輪廓信心
    assert set(_statuses(GARMENT, from_model=False)) == {"no_extras"}


class FakeSegmenter:
    """回傳固定 alpha；外框以 0–1 比例座標描述，套到任何輸入尺寸。"""

    def __init__(
        self, box: tuple[float, float, float, float], unsure_box: tuple[float, float, float, float] | None = None
    ) -> None:
        self.box = box
        self.unsure_box = unsure_box

    @staticmethod
    def _slice(size: tuple[int, int], box: tuple[float, float, float, float]) -> tuple[slice, slice]:
        w, h = size
        x0, y0, x1, y1 = box
        return slice(round(y0 * h), round(y1 * h)), slice(round(x0 * w), round(x1 * w))

    def segment(self, img: Image.Image) -> Segmentation:
        alpha = np.zeros((img.size[1], img.size[0]), np.uint8)
        alpha[self._slice(img.size, self.box)] = 255
        if self.unsure_box is not None:
            alpha[self._slice(img.size, self.unsure_box)] = 128
        return Segmentation(cutout=alpha, from_model=True)


def _check(report: QualityReport, check_id: str) -> str:
    return next(c.status for c in report.checks if c.id == check_id)


def test_uncertain_outline_can_no_longer_score_100() -> None:
    # A/B 12944791 的回歸：照片清楚、單件、佔比足夠，但模型分不清衣服邊界
    photo = make_garment_photo()
    report = clean_garment(photo, FakeSegmenter((0.2, 0.2, 0.8, 0.8), unsure_box=(0.2, 0.2, 0.8, 0.4))).report
    assert _check(report, "garment_outline") == "fail"
    assert not report.ok_to_submit
    assert report.score <= 40


def test_confident_outline_scores_full_marks() -> None:
    report = clean_garment(make_garment_photo(), FakeSegmenter((0.2, 0.2, 0.8, 0.8))).report
    assert _check(report, "garment_outline") == "pass"
    assert _check(report, "no_extras") == "pass"


def test_threshold_engine_skips_model_checks(garment_photo: bytes) -> None:
    ids = {c.id for c in clean_garment(garment_photo, ThresholdRemover()).report.checks}
    assert "garment_outline" not in ids
    assert "no_extras" in ids


def test_outline_threshold_is_between_observed_pass_and_fail() -> None:
    # 文件化的邊界：15 張中通過最高 0.087、失敗最低 0.100；改門檻時這個測試提醒要重看文件
    assert 0.087 < OUTLINE_UNSURE_FAIL < 0.100


@pytest.mark.parametrize("box", [(0.3, 0.1, 0.7, 0.9), (0.05, 0.4, 0.95, 0.6)])
def test_catalog_photo_is_fixed_size_centered_with_white_margin(box: tuple[float, float, float, float]) -> None:
    # 整張深色雜訊圖：切出的矩形邊界就是衣服邊界
    photo = make_plain_photo(size=(1200, 1600))
    result = clean_garment(photo, FakeSegmenter(box))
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
