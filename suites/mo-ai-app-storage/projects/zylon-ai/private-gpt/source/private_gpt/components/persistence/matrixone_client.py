"""Use one MatrixOne database for both the migration runner and async repositories."""
from sqlalchemy import URL, create_engine
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import sessionmaker

class MatrixOneClient:
    def __init__(self, settings):
        database = settings.database
        options = {"schema_translate_map": {"app": None}}
        url = URL.create("matrixone+pymysql", username=database.username, password=database.password,
                         host=database.host, port=database.port, database=database.database)
        self.sync_engine = create_engine(url, execution_options=options)
        self.async_engine = create_async_engine(url.set(drivername="matrixone+asyncmy"), execution_options=options)
        self.sync_session = sessionmaker(self.sync_engine)
        self.async_session = async_sessionmaker(self.async_engine)

    async def close(self):
        await self.async_engine.dispose()
        self.sync_engine.dispose()
