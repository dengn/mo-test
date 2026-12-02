"""MatrixOne storage for AstrBot shared preferences."""
from contextlib import asynccontextmanager
from sqlalchemy.dialects.mysql import insert
from sqlalchemy.ext.asyncio import async_sessionmaker,create_async_engine
from .po import Preference
from .preference_queries import PreferenceQueries

class MatrixOnePreferences(PreferenceQueries):
    def __init__(self,url):
        self.engine=create_async_engine(url,pool_pre_ping=True)
        self.sessions=async_sessionmaker(self.engine,expire_on_commit=False)
        self.ready=False

    @asynccontextmanager
    async def get_db(self):
        if not self.ready:
            async with self.engine.begin() as connection:
                await connection.run_sync(lambda c:Preference.__table__.create(c,checkfirst=True))
            self.ready=True
        async with self.sessions() as session:
            yield session

    async def insert_preference_or_update(self,scope,scope_id,key,value):
        async with self.get_db() as session,session.begin():
            stmt=insert(Preference).values(scope=scope,scope_id=scope_id,key=key,value=value)
            await session.execute(stmt.on_duplicate_key_update(value=stmt.inserted.value))
