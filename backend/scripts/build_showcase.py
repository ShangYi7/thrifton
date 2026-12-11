"""產生 /compare 的離線唯讀展示資料夾（repo 外），不呼叫 Clothsy、不花額度。

用法（backend/，--root 為 A/B 圖片目錄，--out 為輸出目錄，兩者都要在 repo 外）：
    .venv/Scripts/python.exe -m scripts.build_showcase --root <A/B 目錄> --out <展示目錄>
然後在 .env 設 SHOWCASE_DIR=<展示目錄>。
"""

from __future__ import annotations

import argparse
import json
import logging
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.config import PROJECT_ROOT, Settings
from app.imaging import RembgSegmenter, clean_garment
from app.imaging.io import decode_image, encode_jpeg_under, resize_long_edge
from app.showcase import ImageKind, Showcase, ShowcaseCheck, ShowcaseItem, ShowcasePivot, ShowcaseScores
from scripts.ab_experiment import external_directory

logger = logging.getLogger(__name__)
DOCS = PROJECT_ROOT / "docs"
# 原圖縮小展示即可，不必提供圖庫全尺寸
ORIGINAL_LONG_EDGE = 1200


def _ab_scores() -> dict[str, tuple[int, int]]:
    data: dict[str, Any] = json.loads((DOCS / "ab-scores.json").read_text(encoding="utf-8"))
    return {row["id"]: (sum(row["原圖"]), sum(row["整理後"])) for row in data["組別"]}


def _pivot_status() -> dict[str, str]:
    path = DOCS / "pivot-measurements.json"
    if not path.exists():
        return {}
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return {row["id"]: row["decision"] for row in data["decisions"]}


def build(root: Path, out: Path, segmenter: RembgSegmenter) -> Showcase:
    """跑把關、複製既有試穿結果並寫 manifest。"""
    meta: dict[str, Any] = json.loads((DOCS / "showcase-items.json").read_text(encoding="utf-8"))
    scores = _ab_scores()
    pivot_status = _pivot_status()
    items: list[ShowcaseItem] = []
    for entry in meta["items"]:
        item_id: str = entry["id"]
        folder = out / item_id
        folder.mkdir(parents=True, exist_ok=True)
        raw = (root / "garments" / f"{item_id}.jpg").read_bytes()
        images: list[ImageKind] = ["original"]
        preview, _ = encode_jpeg_under(resize_long_edge(decode_image(raw), ORIGINAL_LONG_EDGE))
        (folder / "original.jpg").write_bytes(preview)

        cleaned = clean_garment(raw, segmenter)
        if cleaned.jpeg is not None:
            (folder / "catalog.jpg").write_bytes(cleaned.jpeg)
            images.append("catalog")
        # NOTE: 試穿結果直接複製位元組，保留上游的 AI 內容標記。
        sources: dict[ImageKind, Path] = {
            "tryon-original": root / "results" / f"{item_id}-original-tryon.jpg",
            "tryon-cleaned": root / "results" / f"{item_id}-cleaned-tryon.jpg",
            "tryon-pivot": root / "pivot" / f"{item_id}-catalog-tryon.jpg",
        }
        for kind, source in sources.items():
            if source.is_file():
                shutil.copyfile(source, folder / f"{kind}.jpg")
                images.append(kind)

        status = pivot_status.get(item_id, "not_retested")
        pivot_meta = meta["pivot"].get(item_id, {})
        original_score, cleaned_score = scores[item_id]
        items.append(
            ShowcaseItem(
                id=item_id,
                author=entry["author"],
                source_url=entry["source_url"],
                gate="pass" if cleaned.report.ok_to_submit else "retake",
                score=cleaned.report.score,
                checks=[
                    ShowcaseCheck(id=c.id, label=c.label, status=c.status, advice=c.advice)
                    for c in cleaned.report.checks
                ],
                ab=ShowcaseScores(original=original_score, cleaned=cleaned_score, verdict=entry["ab_verdict"]),
                pivot=ShowcasePivot(
                    status="submitted"
                    if status == "submitted"
                    else "blocked"
                    if status == "blocked"
                    else "not_retested",
                    score=pivot_meta.get("score"),
                    verdict=pivot_meta.get("verdict"),
                ),
                note=entry["note"],
                images=images,
            )
        )
        logger.info("%s %s %s", item_id, items[-1].gate, items[-1].score)
    showcase = Showcase(generated=datetime.now(UTC).isoformat(), license=meta["license"], items=items)
    (out / "manifest.json").write_text(showcase.model_dump_json(indent=2), encoding="utf-8")
    return showcase


def main() -> None:
    parser = argparse.ArgumentParser(description="產生離線唯讀展示資料夾")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    settings = Settings()
    build(
        external_directory(args.root),
        external_directory(args.out),
        RembgSegmenter("cloth_seg", settings.rembg_home),
    )


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
