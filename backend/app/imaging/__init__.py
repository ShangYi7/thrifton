"""照片整理與品質檢查的公開入口。"""

from app.imaging.background import (
    GarmentEngine,
    GarmentSegmenter,
    RembgSegmenter,
    Segmentation,
    ThresholdRemover,
    build_segmenter,
)
from app.imaging.io import ImageDecodeError, prepare_photo_for_upload
from app.imaging.person import (
    Landmark,
    MediaPipePersonDetector,
    PersonDetector,
    PersonDetectorUnavailable,
    check_person_photo,
)
from app.imaging.pipeline import CATALOG_SIZE, CleanedGarment, clean_garment
from app.imaging.quality import QualityCheck, QualityReport

__all__ = [
    "CATALOG_SIZE",
    "CleanedGarment",
    "GarmentEngine",
    "GarmentSegmenter",
    "ImageDecodeError",
    "Landmark",
    "MediaPipePersonDetector",
    "PersonDetector",
    "PersonDetectorUnavailable",
    "QualityCheck",
    "QualityReport",
    "RembgSegmenter",
    "Segmentation",
    "ThresholdRemover",
    "build_segmenter",
    "check_person_photo",
    "clean_garment",
    "prepare_photo_for_upload",
]
