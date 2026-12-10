"""Async SQLAlchemy engine, session factory, and request dependency."""

from collections.abc import AsyncIterator

from pgvector.asyncpg import register_vector
from sqlalchemy import event
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from skillfolio_api.core.config import get_settings

settings = get_settings()
engine = create_async_engine(settings.database_url, pool_pre_ping=True)
SessionFactory = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


@event.listens_for(engine.sync_engine, "connect")
def register_pgvector_types(dbapi_connection: object, _: object) -> None:
    """Register pgvector codecs on each asyncpg connection."""
    dbapi_connection.run_async(register_vector)  # type: ignore[attr-defined]


async def get_db_session() -> AsyncIterator[AsyncSession]:
    """Yield one database session per request and always close it afterwards."""
    async with SessionFactory() as session:
        yield session
