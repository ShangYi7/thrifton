"""人物照檢查：是否只有一個人、是否為全身照（MediaPipe Pose Landmarker）。"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Protocol

import cv2
import numpy as np
from PIL import Image

if TYPE_CHECKING:
    from mediapipe.tasks.python.vision import PoseLandmarker

from app.imaging.io import decode_image
from app.imaging.quality import (
    QualityReport,
    check_blur,
    check_full_body,
    check_person_count,
    check_person_resolution,
    laplacian_variance,
)

# MediaPipe Pose 的關鍵點：鼻子、雙肩、雙髖、雙膝、雙腳踝 —— 全部看得到才算全身照
FULL_BODY_LANDMARKS = (0, 11, 12, 23, 24, 25, 26, 27, 28)
VISIBILITY_MIN = 0.5


@dataclass(frozen=True)
class Landmark:
    x: float  # 0~1，相對於圖寬
    y: float  # 0~1，相對於圖高
    visibility: float


class PersonDetectorUnavailable(RuntimeError):
    """模型檔不存在或 MediaPipe 無法載入。"""


class PersonDetector(Protocol):
    """回傳畫面中每個人的 33 個 pose 關鍵點。"""

    def detect(self, img: Image.Image) -> list[list[Landmark]]: ...


class MediaPipePersonDetector:
    """MediaPipe Tasks API 的 PoseLandmarker。

    num_poses=2：只需要知道「是不是超過一個人」，偵測 2 人就夠了。
    """

    def __init__(self, model_path: str) -> None:
        self._model_path = model_path
        self._landmarker: PoseLandmarker | None = None
        self._lock = threading.Lock()

    def _get(self) -> PoseLandmarker:
        with self._lock:
            if self._landmarker is None:
                if not Path(self._model_path).is_file():
                    raise PersonDetectorUnavailable(
                        f"Pose model not found at {self._model_path}; run scripts/download_models.py"
                    )
                try:
                    from mediapipe.tasks.python import BaseOptions
                    from mediapipe.tasks.python.vision import PoseLandmarker, PoseLandmarkerOptions
                except ImportError as exc:  # pragma: no cover - 依安裝環境而定
                    raise PersonDetectorUnavailable("mediapipe is not installed") from exc
                options = PoseLandmarkerOptions(
                    base_options=BaseOptions(model_asset_path=self._model_path),
                    num_poses=2,
                    min_pose_detection_confidence=0.5,
                )
                self._landmarker = PoseLandmarker.create_from_options(options)
            return self._landmarker

    def detect(self, img: Image.Image) -> list[list[Landmark]]:
        landmarker = self._get()
        import mediapipe as mp

        frame = mp.Image(image_format=mp.ImageFormat.SRGB, data=np.ascontiguousarray(np.asarray(img.convert("RGB"))))
        # PoseLandmarker 物件不保證 thread-safe，序列化呼叫
        with self._lock:
            result = landmarker.detect(frame)
        return [
            [Landmark(x=lm.x, y=lm.y, visibility=float(lm.visibility or 0.0)) for lm in pose]
            for pose in result.pose_landmarks
        ]


def full_body_fraction(landmarks: list[Landmark]) -> float:
    """關鍵點中「可見且在畫面內」的比例。"""
    if len(landmarks) <= max(FULL_BODY_LANDMARKS):
        return 0.0
    ok = 0
    for idx in FULL_BODY_LANDMARKS:
        lm = landmarks[idx]
        if lm.visibility >= VISIBILITY_MIN and 0.0 <= lm.x <= 1.0 and 0.0 <= lm.y <= 1.0:
            ok += 1
    return ok / len(FULL_BODY_LANDMARKS)


def check_person_photo(data: bytes, detector: PersonDetector) -> QualityReport:
    """檢查人物照，回傳品質報告。

    Raises:
        ImageDecodeError: 檔案不是可接受的圖片。
        PersonDetectorUnavailable: 偵測模型無法使用。
    """
    img = decode_image(data).convert("RGB")
    gray = cv2.cvtColor(np.asarray(img), cv2.COLOR_RGB2GRAY)
    poses = detector.detect(img)
    fraction = full_body_fraction(poses[0]) if len(poses) == 1 else None
    checks = [
        check_person_count(len(poses)),
        check_full_body(fraction),
        check_blur(laplacian_variance(gray)),
        check_person_resolution(max(img.size)),
    ]
    return QualityReport.from_checks(checks)
