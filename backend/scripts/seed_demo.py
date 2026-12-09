"""明確執行才建立合成衣服圖與 SQLite 刊登，不在應用啟動時填入資料。"""

from pathlib import Path

from app.config import Settings
from app.demo import garment_image, mannequin_image
from app.imaging import ThresholdRemover
from app.listings import ListingFields, ListingRepository, ListingService
from app.storage import Database


def main() -> None:
    settings = Settings()
    if settings.clothsy_mode != "mock":
        raise RuntimeError("Demo seeding is only allowed in mock mode")
    destination = Path(__file__).resolve().parents[2] / "frontend" / "public" / "demo"
    destination.mkdir(parents=True, exist_ok=True)
    service = ListingService(ListingRepository(Database(settings.db_path)), ThresholdRemover())
    existing, _ = service.page(0, 48)
    titles = {item.title for item in existing}
    for name, title, color, size, cents in [
        ("forest", "Forest stripe everyday tee", (40, 82, 65), "M", 2400),
        ("clay", "Clay stripe weekend tee", (155, 78, 53), "S", 1800),
        ("indigo", "Indigo stripe easy tee", (51, 67, 121), "L", 2800),
    ]:
        raw = garment_image(color)
        (destination / f"{name}-original.jpg").write_bytes(raw)
        if title not in titles:
            service.publish(ListingFields(title=title, size=size, price_cents=cents), raw, "demo-seed")
    (destination / "synthetic-mannequin.jpg").write_bytes(mannequin_image())


if __name__ == "__main__":
    main()
