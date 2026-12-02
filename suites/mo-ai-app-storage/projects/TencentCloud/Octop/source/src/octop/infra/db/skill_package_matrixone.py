"""MatrixOne storage for Octop's skill-package catalog."""
from contextlib import contextmanager

from sqlalchemy import create_engine
from sqlalchemy.pool import NullPool

from octop.infra.db.pool import qmark_to_pyformat


class _CatalogConnection:
    def __init__(self, conn):
        self.conn = conn

    def execute(self, sql, params=()):
        result = self.conn.exec_driver_sql(qmark_to_pyformat(sql), tuple(params))
        return result.mappings() if result.returns_rows else result


class MatrixOneSkillPackagePool:
    dialect = "matrixone"

    def __init__(self, url):
        # The catalog has its own connection lifetime inside a larger RepoBundle.
        self.engine = create_engine(url, poolclass=NullPool)
        with self.engine.begin() as conn:
            conn.exec_driver_sql("""
                CREATE TABLE IF NOT EXISTS skill_packages (
                    id BIGINT PRIMARY KEY AUTO_INCREMENT,
                    skill_package_id VARCHAR(255) NOT NULL UNIQUE,
                    name VARCHAR(512) NOT NULL UNIQUE,
                    description TEXT NOT NULL, created_by VARCHAR(255) NOT NULL,
                    skill_count BIGINT NOT NULL DEFAULT 0, icon_name VARCHAR(255) NOT NULL,
                    icon_url TEXT NOT NULL, copy_policy VARCHAR(32) NOT NULL DEFAULT 'snapshot',
                    allow_download INTEGER NOT NULL DEFAULT 1, shared INTEGER NOT NULL DEFAULT 0,
                    created_at VARCHAR(64) NOT NULL, updated_at VARCHAR(64) NOT NULL
                )
            """)

    @contextmanager
    def connect(self):
        with self.engine.connect() as conn:
            yield _CatalogConnection(conn)

    @contextmanager
    def transaction(self):
        with self.engine.begin() as conn:
            yield _CatalogConnection(conn)

    def close(self):
        self.engine.dispose()
