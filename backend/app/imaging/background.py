"""去背引擎：rembg（u2net）為正式實作，threshold 為純色背景的輕量替代品。"""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Protocol

import numpy as np
from PIL import Image

if TYPE_CHECKING:
    from rembg.sessions.base import BaseSession


class BackgroundRemover(Protocol):
    """輸入任意圖片，回傳同尺寸的 RGBA，alpha 代表前景（衣服）。"""

    def remove(self, img: Image.Image) -> Image.Image: ...


class RembgRemover:
    """用 rembg + u2net 去背。

    模型（~170MB）在第一次呼叫時才下載／載入，所以 import 這個模組不會拖慢啟動或測試。
    """

    def __init__(self, model_name: str = "u2net") -> None:
        self._model_name = model_name
        self._session: BaseSession | None = None
        self._lock = threading.Lock()

    def _get_session(self) -> BaseSession:
        # 多個 request 同時第一次進來時，只建立一次 session
        with self._lock:
            if self._session is None:
                from rembg import new_session  # 延遲 import：onnxruntime 很重

                self._session = new_session(self._model_name)
            return self._session

    def remove(self, img: Image.Image) -> Image.Image:
        from rembg import remove

        out = remove(img.convert("RGB"), session=self._get_session())
        if not isinstance(out, Image.Image):  # rembg 對 PIL 輸入會回 PIL，保險起見檢查
            raise TypeError("rembg returned an unexpected type")
        return out.convert("RGBA")


class ThresholdRemover:
    """把接近背景色的像素當成背景。

    背景色取四個角落的中位數，所以只適用於「乾淨單色背景」的照片；
    用途是開發時不必下載 u2net，以及讓測試可重現。
    """

    def __init__(self, tolerance: int = 40) -> None:
        self._tolerance = tolerance

    def remove(self, img: Image.Image) -> Image.Image:
        if img.mode == "RGBA":
            # 已經有透明度的 PNG 直接沿用
            alpha = np.asarray(img)[..., 3]
            if alpha.min() < 255:
                return img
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
        alpha = np.where(dist > self._tolerance, 255, 0).astype(np.uint8)
        rgba = np.dstack([rgb.astype(np.uint8), alpha])
        return Image.fromarray(rgba, mode="RGBA")


def build_remover(kind: str) -> BackgroundRemover:
    """依設定建立去背引擎。"""
    if kind == "threshold":
        return ThresholdRemover()
    return RembgRemover()
