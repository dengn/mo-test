"""The system database: one engine and session factory per application.

:class:`SqliteDatabase` is built by the application bootstrap and handed to
every repository; nothing in the process reaches for a global engine.
Building it opens nothing and writes nothing -- the engine connects, and the
database directory is created, on first use.
"""

from __future__ import annotations

__all__ = ["SqliteDatabase"]

import os

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine

from everos.config import SqliteSettings
from everos.core.observability.logging import get_logger
from everos.infra.persistence.memory_root import MemoryRoot
from everos.infra.persistence.sqlite._base.engine import create_system_engine
from everos.infra.persistence.sqlite._base.session import create_session_factory
from everos.infra.persistence.sqlite.schema import create_schema

logger = get_logger(__name__)


class SqliteDatabase:
    """The ``system.db`` under one memory root.

    Args:
        root: Memory root whose ``system_db`` this is.
        settings: The ``[sqlite]`` tunables.
    """

    def __init__(self, root: MemoryRoot, settings: SqliteSettings) -> None:
        self._root = root
        self._engine = create_system_engine(root.system_db, settings)
        self._session_factory = create_session_factory(self._engine)
        reflection_url = os.environ.get("EVEROS_REFLECTION_MATRIXONE_URL")
        self._reflection_engine = create_async_engine(reflection_url, pool_pre_ping=True) if reflection_url else None
        self.reflection_session_factory = (
            create_session_factory(self._reflection_engine) if self._reflection_engine else self._session_factory
        )

    @property
    def engine(self) -> AsyncEngine:
        """The async engine; it connects lazily, on the first statement."""
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        """Opens sessions bound to :attr:`engine`."""
        return self._session_factory

    async def create_schema(self) -> int:
        """Create every registered table and add columns an older file lacks.

        Returns:
            The number of registered tables.
        """
        count = await create_schema(self._engine)
        if self._reflection_engine is not None:
            from ._tables import ReflectionReport
            async with self._reflection_engine.begin() as connection:
                await connection.run_sync(lambda db: ReflectionReport.__table__.create(db, checkfirst=True))
                info = "SELECT data_type FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='reflection_report' AND column_name='source_members'"
                if (await connection.exec_driver_sql(info)).scalar_one().lower() == "text":
                    try:
                        await connection.exec_driver_sql("ALTER TABLE reflection_report MODIFY COLUMN source_members LONGTEXT NOT NULL")
                    except SQLAlchemyError:
                        if (await connection.exec_driver_sql(info)).scalar_one().lower() != "longtext":
                            raise
        return count

    async def dispose(self) -> None:
        """Close every pooled connection. Idempotent; the engine stays usable."""
        if self._reflection_engine is not None:
            await self._reflection_engine.dispose()
        await self._engine.dispose()
        logger.info("sqlite_engine_disposed", db_path=str(self._root.system_db))
