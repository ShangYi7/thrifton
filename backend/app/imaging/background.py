"""衣服去背引擎。

- `u2net`（正式）：rembg 的 u2net 通用去背，權重 Apache-2.0（U-2-Net）。只切出畫面主體，
  不知道哪裡是衣服；試穿前把關由 `integrity.py` 用遮罩結構與信心判斷。
- `threshold`：純色背景的開發／測試用替代品，不需下載模型；沒有柔邊信心值，只做結構檢查。

NOTE: 曾評估 `u2net_cloth_seg` 衣服語意分割，但權重沒有標示授權、訓練資料條款未確認；
查過的 SegFormer 衣服模型都受 NVIDIA 非商用授權限制，所以都不放進公開版本（見 docs/licenses.md）。
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

import numpy as np
from PIL import Image

if TYPE_CHECKING:
    from rembg.sessions.base import BaseSession

GarmentEngine = Literal["u2net", "threshold"]


@dataclass(frozen=True)
class Segmentation:
    """去背結果，陣列和輸入圖片同尺寸。

    Attributes:
        cutout: 柔邊 alpha（uint8, 0–255）。
        from_model: alpha 是否為模型輸出的機率；是的話中間值代表模型拿不定，可用來判斷輪廓是否可靠。
    """

    cutout: np.ndarray
    from_model: bool = False


class GarmentSegmenter(Protocol):
    """輸入圖片，回傳去背結果。"""

    def segment(self, img: Image.Image) -> Segmentation: ...


class RembgSegmenter:
    """rembg + u2net 去背。

    模型（~170MB）在第一次呼叫時才下載／載入，import 這個模組不會拖慢啟動或測試。
    model_home 給定時，模型放在 `<model_home>/models/u2net/`（例如 C 槽空間不足時改放其他磁碟）。
    """

    def __init__(self, model_home: str | None = None) -> None:
        self._model_home = model_home
        self._session: BaseSession | None = None
        self._lock = threading.Lock()

    def _get_session(self) -> BaseSession:
        # 多個 request 同時第一次進來時，只建立一次 session
        with self._lock:
            if self._session is None:
                if self._model_home:
                    # NOTE: rembg 只從環境變數讀模型目錄；在 session 建立前寫入一次。
                    os.environ["REMBG_HOME"] = self._model_home
                from rembg import new_session  # 延遲 import：onnxruntime 很重

                self._session = new_session("u2net")
            return self._session

    def segment(self, img: Image.Image) -> Segmentation:
        rgb = img.convert("RGB")
        mask = self._get_session().predict(rgb)[0]
        alpha = np.asarray(mask.convert("L").resize(rgb.size, Image.Resampling.BILINEAR))
        return Segmentation(cutout=alpha, from_model=True)


class ThresholdRemover:
    """把接近背景色的像素當成背景。

    背景色取四個角落的中位數，所以只適用於「乾淨單色背景」的照片；
    用途是開發時不必下載模型，以及讓測試可重現。
    """

    def __init__(self, tolerance: int = 40) -> None:
        self._tolerance = tolerance

    def segment(self, img: Image.Image) -> Segmentation:
        if img.mode == "RGBA":
            # 已經有透明度的 PNG 直接沿用
            alpha = np.asarray(img)[..., 3]
            if alpha.min() < 255:
                return Segmentation(cutout=alpha.copy())
        rgb = np.asarray(img.convert("RGB")).astype(np.int16)
        h, w, _ = rgb.shape
        k = max(1, min(h, w) // 20)
        corners = np.concatenate(
            [
                rgb[:k, :k].reshape(-1, 3),
                rgb[:k, -k:].reshape(-1, 3),
                rgb[-k:, :k].reshape(-1, 3),
                rgb[-k:, -k:].reshape(-1, 3),
            ]
        )
        bg = np.median(corners, axis=0)
        dist = np.abs(rgb - bg).max(axis=2)
        return Segmentation(cutout=np.where(dist > self._tolerance, 255, 0).astype(np.uint8))


def build_segmenter(kind: GarmentEngine, model_home: str | None = None) -> GarmentSegmenter:
    """依設定建立去背引擎。"""
    if kind == "threshold":
        return ThresholdRemover()
    return RembgSegmenter(model_home)
