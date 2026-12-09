"""建立非真人的合成 T-shirt，供本機上傳示範與瀏覽器驗證。"""

from __future__ import annotations

import logging
from pathlib import Path

from tests.conftest import make_garment_photo

logger = logging.getLogger(__name__)


def main() -> None:
    """把合成圖片寫入忽略目錄，不納入投稿素材。"""
    destination = Path(__file__).resolve().parents[2] / "artifacts"
    destination.mkdir(exist_ok=True)
    (destination / "synthetic-shirt.jpg").write_bytes(make_garment_photo())
    (destination / "synthetic-two-shirts.jpg").write_bytes(
        make_garment_photo(size=(1600, 1000), boxes=[(80, 150, 600, 700), (900, 150, 600, 700)])
    )
    (destination / "synthetic-empty.jpg").write_bytes(make_garment_photo(boxes=[]))
    logger.info("saved synthetic fixtures to %s", destination)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    main()
