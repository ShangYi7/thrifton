"""人物照檢查：用假的 pose 偵測器，不使用任何真人照片。"""

from __future__ import annotations

from pathlib import Path

import pytest

from app.imaging import MediaPipePersonDetector, PersonDetectorUnavailable, QualityReport, check_person_photo
from tests.conftest import FakePersonDetector, full_body_pose, make_plain_photo


def _status(report: QualityReport, check_id: str) -> str:
    return next(c.status for c in report.checks if c.id == check_id)


def test_single_full_body_person_passes(person_photo: bytes) -> None:
    report = check_person_photo(person_photo, FakePersonDetector())
    assert report.ok_to_submit
    assert _status(report, "person_count") == "pass"
    assert _status(report, "full_body") == "pass"


def test_no_person_fails(person_photo: bytes) -> None:
    report = check_person_photo(person_photo, FakePersonDetector(poses=[]))
    assert not report.ok_to_submit
    assert _status(report, "person_count") == "fail"


def test_two_people_fail(person_photo: bytes) -> None:
    report = check_person_photo(person_photo, FakePersonDetector(poses=[full_body_pose(), full_body_pose()]))
    assert not report.ok_to_submit
    advice = next(c.advice for c in report.checks if c.id == "person_count")
    assert "only you" in advice


def test_feet_cut_off_is_not_full_body(person_photo: bytes) -> None:
    report = check_person_photo(person_photo, FakePersonDetector(poses=[full_body_pose(ankles_visible=False)]))
    # NOTE: 頭到腳踝必須全部入鏡，不能讓缺腳照通過送出檢查。
    assert _status(report, "full_body") == "fail"
    assert not report.ok_to_submit


def test_mostly_hidden_body_fails(person_photo: bytes) -> None:
    report = check_person_photo(person_photo, FakePersonDetector(poses=[full_body_pose(visible=0.2)]))
    assert _status(report, "full_body") == "fail"
    assert not report.ok_to_submit


def test_small_person_photo_fails_resolution() -> None:
    report = check_person_photo(make_plain_photo(size=(300, 400)), FakePersonDetector())
    assert _status(report, "resolution") == "fail"


def test_missing_pose_model_raises_unavailable(tmp_path: Path, person_photo: bytes) -> None:
    detector = MediaPipePersonDetector(str(tmp_path / "missing.task"))
    with pytest.raises(PersonDetectorUnavailable):
        check_person_photo(person_photo, detector)
