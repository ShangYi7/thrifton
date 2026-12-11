"""衣服分割引擎。

- `cloth_seg`（正式）：rembg 的 `u2net_cloth_seg` 衣服語意分割，只切出衣服類別，排除衣架、掛桿與背景物件；
  同時跑 `u2net` 通用去背，讓完整性檢查比對兩個模型。
- `u2net`（舊方法，保留作對照）：切出畫面主體，衣架與道具會一起被切進來；完整性檢查仍會跑。
- `threshold`：純色背景的開發／測試用替代品，不需下載模型，也不做完整性檢查。

模型授權：rembg 程式為 MIT；`u2net` 權重來自 U-2-Net（Apache-2.0）。`u2net_cloth_seg` 來自
levindabhi/cloth-segmentation，程式碼為 MIT，但權重沒有另外標示授權，且以 Kaggle iMaterialist (Fashion)
2019 資料訓練；商用前須另行確認權重與資料條款。詳見 README。
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, Protocol

import cv2
import numpy as np
from PIL import Image

if TYPE_CHECKING:
    from rembg.sessions.base import BaseSession

GarmentEngine = Literal["cloth_seg", "u2net", "threshold"]

# 衣服模型對畫面中小物件不敏感（A/B 的 6046230 整張圖找不到衣服），
# 所以再對主體外框（外擴 25%）裁切後跑一次，兩次結果取聯集。
SUBJECT_CROP_PADDING = 0.25


@dataclass(frozen=True)
class Segmentation:
    """分割結果，所有陣列都和輸入圖片同尺寸。

    Attributes:
        cutout: 要切出的柔邊 alpha（uint8, 0–255）。
        salient: 通用去背模型的主體遮罩；沒有模型時為 None。
        garment: 衣服模型的遮罩；沒有模型時為 None（不做完整性檢查）。
        class_areas: 衣服模型各類別（上衣、下身、連身）的像素數。
    """

    cutout: np.ndarray
    salient: np.ndarray | None = None
    garment: np.ndarray | None = None
    class_areas: tuple[int, ...] = ()


class GarmentSegmenter(Protocol):
    """輸入 RGB 圖片，回傳分割結果。"""

    def segment(self, img: Image.Image) -> Segmentation: ...


class RembgSegmenter:
    """rembg 雙模型分割。

    模型（各 ~170MB）在第一次呼叫時才下載／載入，import 這個模組不會拖慢啟動或測試。
    model_home 給定時，模型放在 `<model_home>/models/<name>/`（例如 C 槽空間不足時改放其他磁碟）。
    """

    def __init__(self, cutout: Literal["cloth_seg", "u2net"] = "cloth_seg", model_home: str | None = None) -> None:
        self._cutout = cutout
        self._model_home = model_home
        self._sessions: dict[str, BaseSession] = {}
        self._lock = threading.Lock()

    def _session(self, name: str) -> BaseSession:
        # 多個 request 同時第一次進來時，每個模型只建立一次 session
        with self._lock:
            if name not in self._sessions:
                if self._model_home:
                    # NOTE: rembg 只從環境變數讀模型目錄；設定在 session 建立前一次寫入。
                    os.environ["REMBG_HOME"] = self._model_home
                from rembg import new_session  # 延遲 import：onnxruntime 很重

                self._sessions[name] = new_session(name)
            return self._sessions[name]

    def _salient(self, img: Image.Image) -> np.ndarray:
        mask = self._session("u2net").predict(img)[0]
        return np.asarray(mask.convert("L").resize(img.size, Image.Resampling.BILINEAR))

    def _garment_classes(self, img: Image.Image) -> np.ndarray:
        """回傳 (3, h, w) bool：上衣、下身、連身。"""
        masks = self._session("u2net_cloth_seg").predict(img)
        return np.stack([np.asarray(m.convert("L")) > 127 for m in masks])

    def segment(self, img: Image.Image) -> Segmentation:
        rgb = img.convert("RGB")
        w, h = rgb.size
        salient_alpha = self._salient(rgb)
        salient = salient_alpha > 127

        classes = self._garment_classes(rgb)
        ys, xs = np.nonzero(salient)
        if xs.size:
            x0, x1, y0, y1 = int(np.min(xs)), int(np.max(xs)) + 1, int(np.min(ys)), int(np.max(ys)) + 1
            pw, ph = round((x1 - x0) * SUBJECT_CROP_PADDING), round((y1 - y0) * SUBJECT_CROP_PADDING)
            cx0, cy0, cx1, cy1 = max(0, x0 - pw), max(0, y0 - ph), min(w, x1 + pw), min(h, y1 + ph)
            if (cx1 - cx0) * (cy1 - cy0) < 0.9 * w * h:
                cropped = self._garment_classes(rgb.crop((cx0, cy0, cx1, cy1)))
                classes[:, cy0:cy1, cx0:cx1] |= cropped
        garment = classes.any(axis=0)
        # NOTE: 全圖與裁切兩次預測可能把同一件衣服標成不同類別（上衣／連身），
        # 只算「沒有和其他類別重疊」的像素，才不會把一件衣服誤判成兩件。
        overlap = classes.sum(axis=0) > 1
        class_areas = tuple(int((c & ~overlap).sum()) for c in classes)

        if self._cutout == "u2net":
            cutout = salient_alpha
        else:
            # 衣服模型以 768px 預測後最近鄰放大，邊緣鋸齒明顯；輕微模糊做出柔邊
            k = max(3, (min(w, h) // 400) | 1)
            cutout = cv2.GaussianBlur(garment.astype(np.uint8) * 255, (k, k), 0)
        return Segmentation(cutout=cutout, salient=salient, garment=garment, class_areas=class_areas)


class ThresholdRemover:
    """把接近背景色的像素當成背景。

    背景色取四個角落的中位數，所以只適用於「乾淨單色背景」的照片；
    用途是開發時不必下載模型，以及讓測試可重現。沒有衣服模型，因此不做完整性檢查。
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
    """依設定建立分割引擎。"""
    if kind == "threshold":
        return ThresholdRemover()
    return RembgSegmenter(cutout=kind, model_home=model_home)
