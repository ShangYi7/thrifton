"""明確執行才建立合成衣服圖與 SQLite 刊登，不在本機開發啟動時填入資料。"""

from pathlib import Path

from app.config import Settings
from app.demo import seed_demo_listings
from app.imaging import ThresholdRemover
from app.listings import ListingRepository, ListingService
from app.storage import Database


def main() -> None:
    settings = Settings()
    if settings.clothsy_mode != "mock":
        raise RuntimeError("Demo seeding is only allowed in mock mode")
    destination = Path(__file__).resolve().parents[2] / "frontend" / "public" / "demo"
    service = ListingService(ListingRepository(Database(settings.db_path)), ThresholdRemover())
    seed_demo_listings(service, public_dir=destination)


if __name__ == "__main__":
    main()
