"""下載 MediaPipe Pose Landmarker 模型（Apache-2.0）。u2net 由 rembg 第一次使用時自動下載。

用法：python scripts/download_models.py
"""

from __future__ import annotations

import logging
import sys
import urllib.request
from pathlib import Path

POSE_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/"
    "pose_landmarker_lite/float16/latest/pose_landmarker_lite.task"
)
DEST = Path(__file__).resolve().parent.parent / "models" / "pose_landmarker_lite.task"
logger = logging.getLogger(__name__)


def main() -> int:
    if DEST.is_file():
        logger.info("already present: %s", DEST)
        return 0
    DEST.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEST.with_suffix(".part")
    logger.info("downloading %s", POSE_URL)
    urllib.request.urlretrieve(POSE_URL, tmp)
    tmp.replace(DEST)
    logger.info("saved to %s (%d KB)", DEST, DEST.stat().st_size // 1024)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    sys.exit(main())
