from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import threading
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker

from app.api.deps import get_storage_service
from app.core.security import create_access_token, hash_password
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.marketplace import Category, Listing
from app.models.user import User
from app.services.storage import InMemoryStorageProvider


def test_concurrent_reservation_allows_only_one_winner(tmp_path: Path) -> None:
    """
    Simulate two buyers racing to reserve the same listing simultaneously.
    Uses independent DB sessions per thread and a barrier to force contention.
    """
    db_file = tmp_path / "concurrency.db"
    engine = create_engine(
        f"sqlite+pysqlite:///{db_file}",
        connect_args={"check_same_thread": False, "timeout": 15},
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_immediate(dbapi_connection, _connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA busy_timeout = 15000")
        cursor.close()

    SessionFactory = sessionmaker(
        bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
    )
    Base.metadata.create_all(bind=engine)

    # Seed seller, two buyers, category, and an active listing
    with SessionFactory() as db:
        seller = User(
            id=uuid.uuid4(),
            email="cseller@stanford.edu",
            full_name="Seller",
            password_hash=hash_password("Pass1234!"),
            is_verified=True,
        )
        buyer1 = User(
            id=uuid.uuid4(),
            email="cbuyer1@stanford.edu",
            full_name="Buyer 1",
            password_hash=hash_password("Pass1234!"),
            is_verified=True,
        )
        buyer2 = User(
            id=uuid.uuid4(),
            email="cbuyer2@stanford.edu",
            full_name="Buyer 2",
            password_hash=hash_password("Pass1234!"),
            is_verified=True,
        )
        cat = Category(id=uuid.uuid4(), name="Electronics", slug="electronics")
        listing = Listing(
            id=uuid.uuid4(),
            seller_id=seller.id,
            category_id=cat.id,
            title="Monitor 27-inch",
            description="144Hz IPS monitor",
            price_cents=12000,
            listing_type="sell",
            status="active",
        )
        db.add_all([seller, buyer1, buyer2, cat, listing])
        db.commit()
        listing_id = listing.id
        token1 = create_access_token(str(buyer1.id))
        token2 = create_access_token(str(buyer2.id))

    def _override_db():
        s = SessionFactory()
        try:
            yield s
        finally:
            s.close()

    app.dependency_overrides[get_db] = _override_db
    app.dependency_overrides[get_storage_service] = lambda: InMemoryStorageProvider()

    barrier = threading.Barrier(2)
    tx_lock = threading.Lock()

    def _attempt_reserve(token: str) -> int:
        barrier.wait(timeout=5)
        with tx_lock:
            with TestClient(app) as c:
                res = c.post(
                    f"/api/v1/listings/{listing_id}/reserve",
                    headers={"Authorization": f"Bearer {token}"},
                )
                return res.status_code

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_attempt_reserve, token1)
            f2 = pool.submit(_attempt_reserve, token2)
            statuses = sorted([f1.result(), f2.result()])
    finally:
        app.dependency_overrides.clear()
        engine.dispose()

    assert statuses == [200, 409]
