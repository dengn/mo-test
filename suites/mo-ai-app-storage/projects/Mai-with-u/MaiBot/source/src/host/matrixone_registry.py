"""宿主登记表的 MatrixOne 驱动，每个工作区使用专属数据库。"""
from contextlib import contextmanager
from typing import Iterator

from sqlalchemy import create_engine, inspect
from sqlalchemy.engine import Connection

class RegistryConnection:
    def __init__(self, connection: Connection) -> None:
        self.connection = connection

    def execute(self, statement: str, params: tuple = ()):
        result = self.connection.exec_driver_sql(statement.replace("?", "%s"), params)
        return result.mappings() if result.returns_rows else result


class MatrixOneRegistry:
    def __init__(self, url: str) -> None:
        self.engine = create_engine(url, pool_pre_ping=True)
        with self.engine.connect() as connection:
            if "matrixone" not in connection.exec_driver_sql("SELECT VERSION()").scalar_one().lower():
                raise ValueError("宿主注册表需要 MatrixOne 数据库")

    def exists(self) -> bool:
        return inspect(self.engine).has_table("bots")

    def create(self, version: int) -> None:
        with self.engine.begin() as connection:
            connection.exec_driver_sql("""CREATE TABLE bots (
                bot_id CHAR(32) PRIMARY KEY, name VARCHAR(100) NOT NULL, directory VARCHAR(2048) NOT NULL UNIQUE,
                owned INTEGER NOT NULL, created_at VARCHAR(40) NOT NULL,
                initialization ENUM('initializing','initialized','failed') NOT NULL, error TEXT,
                desired_state ENUM('running','stopped') NOT NULL, restart_policy ENUM('on-failure','never') NOT NULL,
                CHECK (length(bot_id)=32), CHECK (length(name)>0), CHECK (owned IN (0,1)))""")
            connection.exec_driver_sql("CREATE TABLE maibot_registry_meta(version INT PRIMARY KEY)")
            connection.exec_driver_sql("INSERT INTO maibot_registry_meta VALUES(%s)",(version,))

    @contextmanager
    def connect(self, version: int) -> Iterator[RegistryConnection]:
        with self.engine.begin() as connection:
            actual = connection.exec_driver_sql("SELECT version FROM maibot_registry_meta").scalar_one()
            if actual != version:
                raise ValueError(f"不支持的宿主注册表版本: {actual}")
            yield RegistryConnection(connection)
