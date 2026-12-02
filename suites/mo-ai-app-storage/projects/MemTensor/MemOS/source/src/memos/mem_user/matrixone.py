"""MatrixOne storage for the MemOS user, cube, access and configuration models."""

from sqlalchemy import DateTime, Enum, MetaData, String, Text, create_engine
from sqlalchemy.dialects.mysql import DATETIME, LONGTEXT
from sqlalchemy.engine import URL, Engine
from sqlalchemy.orm import sessionmaker

from memos.mem_user.persistent_user_manager import PersistentUserManager
from memos.mem_user.user_manager import Base


def _create_tables(engine: Engine) -> None:
    # Compile a private copy for MatrixOne; the shared ORM keeps its Python
    # role enum and datetime conversion on every backend.
    metadata = MetaData()
    for table in Base.metadata.sorted_tables:
        target = table.to_metadata(metadata)
        for column in target.columns:
            if isinstance(column.type, DateTime):
                column.type = DATETIME(fsp=6)
            elif isinstance(column.type, Enum):
                column.type = String(20)
            elif isinstance(column.type, Text) or column.name == "cube_path":
                column.type = LONGTEXT()
            elif isinstance(column.type, String) and column.type.length is None:
                column.type = String(16383)
    metadata.create_all(engine)


class MatrixOneUserManager(PersistentUserManager):
    """Use the original MemOS ORM methods against MatrixOne via its MySQL protocol."""

    def __init__(
        self,
        user_id: str,
        host: str,
        port: int,
        username: str,
        password: str,
        database: str,
        charset: str,
    ) -> None:
        url = URL.create(
            "mysql+pymysql",
            username=username,
            password=password,
            host=host,
            port=port,
            database=database,
            query={"charset": charset},
        )
        self.engine = create_engine(url, pool_pre_ping=True)
        try:
            with self.engine.connect() as connection:
                version = connection.exec_driver_sql("SELECT VERSION()").scalar_one()
            if "matrixone" not in version.lower():
                raise ValueError("The configured endpoint must be a MatrixOne database")
            _create_tables(self.engine)
            self.SessionLocal = sessionmaker(autoflush=False, bind=self.engine)
            self._init_root_user(user_id)
            if self.get_user(user_id) is None:
                raise ValueError("The configured MatrixOne user could not be initialized")
        except Exception:
            self.engine.dispose()
            raise
