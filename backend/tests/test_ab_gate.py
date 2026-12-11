"""用 A/B 實驗的 15 張真實圖庫照驗證把關結果（需要本機圖片與模型，沒有就跳過）。

圖片不進 Git：預設讀 `G:/temp/thrifton-private/ab/garments`，可用 THRIFTON_AB_GARMENTS 改；
模型目錄讀 REMBG_HOME（預設 `G:/temp/thrifton-models`）。每張約 5 秒，30 次共約 3 分鐘。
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
MODELS = [Path(MODEL_HOME) / "models" / name / f"{name}.onnx" for name in ("u2net", "u2net_cloth_seg")]

pytestmark = [
    pytest.mark.models,
    pytest.mark.skipif(
        not GARMENTS.is_dir() or not all(model.is_file() for model in MODELS),
        reason="A/B images or rembg models are not available on this machine",
    ),
]

_segmenters: dict[str, RembgSegmenter] = {}


def _segmenter(mode: str) -> RembgSegmenter:
    if mode not in _segmenters:
        _segmenters[mode] = RembgSegmenter("cloth_seg" if mode == "cloth_seg" else "u2net", MODEL_HOME)
    return _segmenters[mode]


@pytest.mark.parametrize("mode", ["cloth_seg", "u2net"])
@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_gate_matches_ab_expectation(case: dict[str, Any], mode: str) -> None:
    expected = case[mode]
    result = clean_garment((GARMENTS / f"{case['id']}.jpg").read_bytes(), _segmenter(mode))
    report = result.report
    statuses = {check.id: check.status for check in report.checks}
    summary = {check.id: (check.status, check.value) for check in report.checks}

    assert report.ok_to_submit == (expected["verdict"] == "pass"), summary
    for check_id in expected.get("must_fail", []):
        assert statuses[check_id] == "fail", summary
    for check_id in expected.get("must_warn", []):
        assert statuses[check_id] == "warn", summary
    # 「衣身被刪、分數 100」不能再出現：要重拍的照片分數一律封頂
    if expected["verdict"] == "retake":
        assert report.score <= 40, summary
    if expected.get("must_warn"):
        assert report.score <= 89, summary
