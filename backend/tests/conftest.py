from collections.abc import Generator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.api.deps import get_email_service, get_storage_service
from app.api.v1.auth import login_rate_limiter
from app.api.v1.chat import chat_rate_limiter
from app.core.idempotency import idempotency_store
from app.core.metrics import metrics
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.marketplace import Category
from app.services.email import InMemoryEmailProvider
from app.services.storage import InMemoryStorageProvider

TEST_DATABASE_URL = "sqlite+pysqlite:///:memory:"

engine = create_engine(
    TEST_DATABASE_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSessionLocal = sessionmaker(
    bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
)


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def email_outbox() -> InMemoryEmailProvider:
    return InMemoryEmailProvider()


@pytest.fixture()
def storage_provider() -> InMemoryStorageProvider:
    return InMemoryStorageProvider()


@pytest.fixture()
def sample_category(db_session: Session) -> Category:
    category = Category(name="Textbooks", slug="textbooks")
    db_session.add(category)
    db_session.commit()
    db_session.refresh(category)
    return category


@pytest.fixture()
def client(
    db_session: Session,
    email_outbox: InMemoryEmailProvider,
    storage_provider: InMemoryStorageProvider,
) -> Generator[TestClient, None, None]:
    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    app.dependency_overrides[get_email_service] = lambda: email_outbox
    app.dependency_overrides[get_storage_service] = lambda: storage_provider
    login_rate_limiter.reset()
    chat_rate_limiter.reset()
    idempotency_store.reset()
    metrics.reset()

    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    login_rate_limiter.reset()
    chat_rate_limiter.reset()
    idempotency_store.reset()
    metrics.reset()
