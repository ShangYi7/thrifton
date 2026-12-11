"""從 repo 外的結果建立四欄對照圖與可重算的區域色差輔助量測。"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps
from pydantic import BaseModel, Field, TypeAdapter, model_validator

from app.config import PROJECT_ROOT
from scripts.ab_experiment import REPORT, Report, external_directory


class Region(BaseModel):
    """以原圖比例人工選定衣服內部區域；不宣稱是自動語意分割。"""

    x0: float = Field(ge=0, lt=1)
    y0: float = Field(ge=0, lt=1)
    x1: float = Field(gt=0, le=1)
    y1: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def check_order(self) -> Region:
        if self.x0 >= self.x1 or self.y0 >= self.y1:
            raise ValueError("Invalid region bounds")
        return self


def median_lab(image: Image.Image, region: Region) -> list[float]:
    """固定區域 RGB 轉 CIELAB 後取中位數，減少少量圖案／反光像素影響。"""
    box = (
        round(image.width * region.x0),
        round(image.height * region.y0),
        round(image.width * region.x1),
        round(image.height * region.y1),
    )
    rgb = np.asarray(image.convert("RGB").crop(box), dtype=np.float32) / 255
    lab = cv2.cvtColor(rgb, cv2.COLOR_RGB2LAB)
    return [round(float(value), 4) for value in np.median(lab.reshape(-1, 3), axis=0)]


def composite(root: Path, sample_id: str) -> Path:
    """等比例完整呈現四張圖；缺圖保留空格並標記，不補造結果。"""
    paths = [
        root / "garments" / f"{sample_id}.jpg",
        root / "results" / f"{sample_id}-original-tryon.jpg",
        root / "results" / f"{sample_id}-cleaned.jpg",
        root / "results" / f"{sample_id}-cleaned-tryon.jpg",
    ]
    labels = ["衣服原圖", "原圖試穿", "整理後衣服", "整理後試穿"]
    sheet = Image.new("RGB", (1680, 680), "#f5f3ee")
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.truetype("C:/Windows/Fonts/msjh.ttc", 24)
    draw.text((20, 12), f"ThriftOn A/B · {sample_id} · 完全虛構成年人", font=font, fill="#242424")
    for index, (path, label) in enumerate(zip(paths, labels, strict=True)):
        x = index * 420
        draw.text((x + 20, 52), label, font=font, fill="#242424")
        if path.exists():
            with Image.open(path) as source:
                image = ImageOps.exif_transpose(source).convert("RGB")
                image.thumbnail((400, 560), Image.Resampling.LANCZOS)
                sheet.paste(image, (x + (420 - image.width) // 2, 96 + (560 - image.height) // 2))
        else:
            draw.text((x + 20, 240), "上游未產生結果", font=font, fill="#9f3030")
    destination = root / "results" / f"{sample_id}-comparison.jpg"
    sheet.save(destination, quality=95)
    return destination


def main() -> None:
    """只處理既有圖片，不呼叫 API。"""
    parser = argparse.ArgumentParser(description="A/B 對照圖與區域色差")
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    root = external_directory(args.root)
    report = Report.model_validate_json(REPORT.read_text(encoding="utf-8"))
    rois = TypeAdapter(dict[str, Region]).validate_json(
        (PROJECT_ROOT / "docs" / "ab-color-rois.json").read_text(encoding="utf-8")
    )
    # NOTE: 所有試穿採相同胸部框，沒有為某個版本另挑有利位置。
    torso = Region(x0=0.43, y0=0.36, x1=0.57, y1=0.44)
    measurements: list[dict[str, object]] = []
    for sample_id, roi in rois.items():
        if not any(attempt.id == sample_id for attempt in report.attempts):
            continue
        composite(root, sample_id)
        with Image.open(root / "garments" / f"{sample_id}.jpg") as source:
            reference = median_lab(ImageOps.exif_transpose(source), roi)
        entry: dict[str, object] = {"id": sample_id, "reference_median_lab": reference}
        for variant in ("original", "cleaned"):
            path = root / "results" / f"{sample_id}-{variant}-tryon.jpg"
            if not path.exists():
                entry[variant] = None
                continue
            with Image.open(path) as result:
                color = median_lab(result, torso)
            distance = float(np.linalg.norm(np.asarray(reference) - np.asarray(color)))
            entry[variant] = {
                "median_lab": color,
                "delta_e76": round(distance, 2),
                "result_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            }
        measurements.append(entry)
    output = {"result_roi": torso.model_dump(), "measurements": measurements}
    (PROJECT_ROOT / "docs" / "ab-color-measurements.json").write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # NOTE: 只列相對私人資料夾的檔名與雜湊，不保存圖片或暫時可讀的上游 URL。
    artifacts: list[dict[str, object]] = []
    for sample_id in rois:
        paths = [root / "garments" / f"{sample_id}.jpg"]
        paths.extend(
            root / "results" / f"{sample_id}-{suffix}.jpg"
            for suffix in ("cleaned", "original-tryon", "cleaned-tryon", "comparison")
        )
        for path in paths:
            if not path.exists():
                continue
            data = path.read_bytes()
            with Image.open(path) as image:
                dimensions = [image.width, image.height]
            artifacts.append(
                {
                    "file": path.relative_to(root).as_posix(),
                    "sha256": hashlib.sha256(data).hexdigest(),
                    "bytes": len(data),
                    "dimensions": dimensions,
                }
            )
    (PROJECT_ROOT / "docs" / "ab-artifacts.json").write_text(
        json.dumps({"generated_at": datetime.now(UTC).isoformat(), "artifacts": artifacts}, indent=2),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
