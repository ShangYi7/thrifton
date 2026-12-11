"""用 A/B 實驗的 15 張真實圖庫照驗證預設引擎的把關結果（需要本機圖片與模型，沒有就跳過）。

圖片不進 Git：預設讀 `G:/temp/thrifton-private/ab/garments`，可用 THRIFTON_AB_GARMENTS 改；
模型目錄讀 REMBG_HOME（預設 `G:/temp/thrifton-models`）。每張約 2 秒。

NOTE: 門檻只用這 15 張定出，這個測試能防退步，不能證明在其他照片上一樣準（見 docs/pivot-results.md）。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import pytest

from app.imaging import RembgSegmenter, clean_garment

CASES: list[dict[str, Any]] = json.loads(
    (Path(__file__).parent / "fixtures" / "ab_gate_cases.json").read_text(encoding="utf-8")
)["cases"]
GARMENTS = Path(os.environ.get("THRIFTON_AB_GARMENTS", "G:/temp/thrifton-private/ab/garments"))
MODEL_HOME = os.environ.get("REMBG_HOME", "G:/temp/thrifton-models")
MODEL = Path(MODEL_HOME) / "models" / "u2net" / "u2net.onnx"

pytestmark = [
    pytest.mark.models,
    pytest.mark.skipif(
        not GARMENTS.is_dir() or not MODEL.is_file(),
        reason="A/B images or the u2net model are not available on this machine",
    ),
]

_segmenter: list[RembgSegmenter] = []


def _engine() -> RembgSegmenter:
    if not _segmenter:
        _segmenter.append(RembgSegmenter(MODEL_HOME))
    return _segmenter[0]


@pytest.mark.parametrize(
    "case",
    [
        pytest.param(case, marks=pytest.mark.xfail(strict=True, reason=case["why"])) if case.get("known_miss") else case
        for case in CASES
    ],
    ids=[case["id"] for case in CASES],
)
def test_gate_matches_ab_expectation(case: dict[str, Any]) -> None:
    result = clean_garment((GARMENTS / f"{case['id']}.jpg").read_bytes(), _engine())
    report = result.report
    statuses = {check.id: check.status for check in report.checks}
    summary = {check.id: (check.status, check.value) for check in report.checks}

    assert report.ok_to_submit == (case["verdict"] == "pass"), summary
    for check_id in case.get("must_fail", []):
        assert statuses.get(check_id) == "fail", summary
    # 「衣身被刪、分數 100」不能再出現：要重拍的照片分數一律封頂
    if case["verdict"] == "retake":
        assert report.score <= 40, summary
