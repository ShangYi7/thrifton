"""衣服照片整理流程與品質檢查。全部用合成圖片 + ThresholdRemover，不需要下載 u2net。"""

from __future__ import annotations

import io

import numpy as np
import pytest
from PIL import Image

from app.imaging import CATALOG_SIZE, ImageDecodeError, QualityReport, ThresholdRemover, clean_garment
from app.imaging.io import CLOTHSY_MAX_BYTES, prepare_photo_for_upload
from tests.conftest import make_garment_photo

remover = ThresholdRemover()


def _check(report: QualityReport, check_id: str) -> tuple[str, float | None, str]:
    c = next(c for c in report.checks if c.id == check_id)
    return c.status, c.value, c.advice


def _decode(jpeg: bytes) -> Image.Image:
    return Image.open(io.BytesIO(jpeg))


def test_clean_photo_passes_and_outputs_white_background(garment_photo: bytes) -> None:
    result = clean_garment(garment_photo, remover)

    assert result.jpeg is not None
    assert result.report.ok_to_submit
    assert all(c.status == "pass" for c in result.report.checks), result.report.checks
    assert result.report.score == 100
    img = _decode(result.jpeg)
    assert img.format == "JPEG"
    assert len(result.jpeg) < CLOTHSY_MAX_BYTES
    # 四個角落都應該是白色（原本背景是淺灰）
    arr = np.asarray(img.convert("RGB")).astype(int)
    for corner in (arr[2, 2], arr[2, -3], arr[-3, 2], arr[-3, -3]):
        assert corner.min() > 245, corner


def test_output_is_fixed_size_catalog_photo(garment_photo: bytes) -> None:
    # 不論原圖比例，上架照都是同一個 3:4 白底尺寸
    for photo in (garment_photo, make_garment_photo(size=(1600, 900), boxes=[(500, 100, 600, 700)])):
        result = clean_garment(photo, remover)
        assert (result.width, result.height) == CATALOG_SIZE


def test_large_photo_is_downscaled_to_1600_long_edge() -> None:
    photo = make_garment_photo(size=(4000, 3000))
    result = clean_garment(photo, remover)
    assert result.jpeg is not None
    assert max(result.width, result.height) <= 1600
    assert (result.original_width, result.original_height) == (4000, 3000)


def test_blurry_photo_fails_blur_check() -> None:
    photo = make_garment_photo(blur_radius=6)
    status, value, advice = _check(clean_garment(photo, remover).report, "blur")
    assert status == "fail"
    assert value is not None and value < 40
    assert "steady" in advice


def test_low_resolution_fails() -> None:
    photo = make_garment_photo(size=(300, 400))
    report = clean_garment(photo, remover).report
    status, _, advice = _check(report, "resolution")
    assert status == "fail"
    assert not report.ok_to_submit
    assert "closer" in advice.lower()


def test_tiny_garment_fails_coverage() -> None:
    photo = make_garment_photo(size=(2000, 2000), boxes=[(900, 900, 300, 300)])
    status, value, _ = _check(clean_garment(photo, remover).report, "coverage")
    assert status == "fail"
    assert value is not None and value < 0.05


def test_two_garments_fail_single_garment_check() -> None:
    photo = make_garment_photo(size=(1600, 1000), boxes=[(80, 150, 600, 700), (900, 150, 600, 700)])
    status, value, advice = _check(clean_garment(photo, remover).report, "single_garment")
    assert status == "fail"
    assert value == 2
    assert "one garment" in advice


def test_small_speck_is_not_counted_as_second_garment() -> None:
    # 主要衣服 + 一個很小的雜點（像標籤或灰塵）
    photo = make_garment_photo(boxes=[(180, 240, 840, 1120), (20, 20, 25, 25)])
    status, value, _ = _check(clean_garment(photo, remover).report, "single_garment")
    assert status == "pass"
    assert value == 1


def test_garment_cut_off_fails_framing() -> None:
    photo = make_garment_photo(size=(1000, 1000), boxes=[(-100, -100, 1300, 1300)])
    report = clean_garment(photo, remover).report
    status, _, advice = _check(report, "framing")
    assert status == "fail"
    assert "cut off" in advice
    assert not report.ok_to_submit
    assert report.score <= 40


def test_garment_touching_one_edge_warns_framing() -> None:
    photo = make_garment_photo(size=(1200, 1600), boxes=[(180, 400, 840, 1200)])
    report = clean_garment(photo, remover).report
    assert _check(report, "framing")[0] == "warn"
    assert report.ok_to_submit
    assert report.score <= 89


def test_empty_background_returns_no_image() -> None:
    photo = make_garment_photo(boxes=[])
    result = clean_garment(photo, remover)
    assert result.jpeg is None
    assert not result.report.ok_to_submit
    status, value, _ = _check(result.report, "single_garment")
    assert (status, value) == ("fail", 0)


def test_png_with_alpha_is_used_directly() -> None:
    img = Image.new("RGBA", (800, 1000), (0, 0, 0, 0))
    tex = Image.open(io.BytesIO(make_garment_photo(size=(800, 1000)))).convert("RGBA")
    mask = Image.new("L", (800, 1000), 0)
    mask.paste(255, (150, 150, 650, 850))
    img.paste(tex, mask=mask)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    result = clean_garment(buf.getvalue(), remover)
    assert result.jpeg is not None
    assert _check(result.report, "single_garment")[0] == "pass"


def test_every_check_has_english_advice(garment_photo: bytes) -> None:
    for photo in (garment_photo, make_garment_photo(blur_radius=6), make_garment_photo(boxes=[])):
        for check in clean_garment(photo, remover).report.checks:
            assert check.advice.strip()
            assert check.advice.isascii()


@pytest.mark.parametrize(
    ("data", "fragment"),
    [
        (b"", "empty"),
        (b"not an image at all", "couldn't read"),
    ],
)
def test_invalid_uploads_raise_decode_error(data: bytes, fragment: str) -> None:
    with pytest.raises(ImageDecodeError, match=fragment):
        clean_garment(data, remover)


def test_unsupported_format_is_rejected() -> None:
    buf = io.BytesIO()
    Image.new("RGB", (100, 100)).save(buf, format="GIF")
    with pytest.raises(ImageDecodeError, match="Unsupported"):
        clean_garment(buf.getvalue(), remover)


def test_prepare_photo_for_upload_limits_size() -> None:
    jpeg = prepare_photo_for_upload(make_garment_photo(size=(3000, 4000), fmt="PNG"))
    img = _decode(jpeg)
    assert img.format == "JPEG"
    assert max(img.size) == 1600
    assert len(jpeg) < CLOTHSY_MAX_BYTES
