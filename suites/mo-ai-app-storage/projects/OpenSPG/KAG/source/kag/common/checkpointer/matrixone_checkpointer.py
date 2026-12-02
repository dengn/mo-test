"""MatrixOne checkpoint backend for JSON-compatible pipeline progress records."""
import hashlib
import json
import os
from kag.common.checkpointer.base import CheckPointer

@CheckPointer.register("matrixone")
class MatrixOneCheckPointer(CheckPointer):
    def __init__(self, ckpt_dir: str, rank: int = 0, world_size: int = 1, url: str | None = None):
        self.url=url or os.environ["KAG_CHECKPOINT_MATRIXONE_URL"]
        super().__init__(ckpt_dir,rank,world_size)

    def open(self):
        from sqlalchemy.exc import SQLAlchemyError
        from sqlalchemy import create_engine
        self.scope=hashlib.sha256(os.path.abspath(self._ckpt_file_path).encode()).hexdigest()
        engine=create_engine(self.url,pool_pre_ping=True)
        with engine.begin() as db:
            db.exec_driver_sql("""CREATE TABLE IF NOT EXISTS kag_checkpoints (
                scope CHAR(64), record_key VARCHAR(1024), payload LONGTEXT NOT NULL,
                PRIMARY KEY(scope,record_key))""")
            info = "SELECT data_type FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='kag_checkpoints' AND column_name='payload'"
            if db.exec_driver_sql(info).scalar_one().lower() == "text":
                try:
                    db.exec_driver_sql("ALTER TABLE kag_checkpoints MODIFY COLUMN payload LONGTEXT NOT NULL")
                except SQLAlchemyError:
                    if db.exec_driver_sql(info).scalar_one().lower() != "longtext":
                        raise
        return engine

    def write_to_ckpt(self,key,value):
        from sqlalchemy import text
        encoded=json.dumps(value,ensure_ascii=False,allow_nan=False)
        with self._ckpt.begin() as conn:
            conn.execute(text("""INSERT INTO kag_checkpoints VALUES(:scope,:key,:payload)
                ON DUPLICATE KEY UPDATE payload=VALUES(payload)"""),dict(scope=self.scope,key=key,payload=encoded))

    def read_from_ckpt(self,key):
        from sqlalchemy import text
        with self._ckpt.connect() as conn:
            payload=conn.execute(text("SELECT payload FROM kag_checkpoints WHERE scope=:scope AND record_key=:key"),dict(scope=self.scope,key=key)).scalar_one_or_none()
        return None if payload is None else json.loads(payload)

    def exists(self,key):
        from sqlalchemy import text
        with self._ckpt.connect() as conn:
            return conn.execute(text("SELECT 1 FROM kag_checkpoints WHERE scope=:scope AND record_key=:key"),dict(scope=self.scope,key=key)).first() is not None

    def size(self):
        from sqlalchemy import text
        with self._ckpt.connect() as conn:return conn.execute(text("SELECT COUNT(*) FROM kag_checkpoints WHERE scope=:scope"),{"scope":self.scope}).scalar_one()

    def keys(self):
        from sqlalchemy import text
        with self._ckpt.connect() as conn:return list(conn.execute(text("SELECT record_key FROM kag_checkpoints WHERE scope=:scope"),{"scope":self.scope}).scalars())

    def _close(self):
        self._ckpt.dispose()
