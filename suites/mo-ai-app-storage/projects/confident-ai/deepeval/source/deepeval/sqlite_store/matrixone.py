"""MatrixOne transport for the local evaluation store's normalized, versioned tables."""
import re
from urllib.parse import unquote, urlsplit

def is_matrixone(path):
    return isinstance(path, str) and path.startswith("matrixone://")

class EvaluationConnection:
    def __init__(self, url):
        import pymysql
        uri=urlsplit(url)
        self.raw=pymysql.connect(host=uri.hostname, port=uri.port or 6001, user=unquote(uri.username or ""), password=unquote(uri.password or ""), database=unquote(uri.path.lstrip("/")), charset="utf8mb4")
        self.row_factory=None

    def execute(self, sql, params=()):
        from pymysql.cursors import DictCursor
        cursor=self.raw.cursor(DictCursor) if self.row_factory else self.raw.cursor()
        cursor.execute(sql.replace("?", "%s").replace('"order"', "`order`"), params)
        return cursor

    def executemany(self, sql, params):
        cursor=self.raw.cursor()
        cursor.executemany(sql.replace("?", "%s"), params)
        return cursor

    def __enter__(self):
        return self

    def __exit__(self, typ, value, trace):
        if typ is None:
            self.raw.commit()
        else:
            self.raw.rollback()

    def close(self):
        self.raw.close()

def initialize(url, migrations, version, split):
    conn=EvaluationConnection(url)
    try:
        conn.execute("CREATE TABLE IF NOT EXISTS deepeval_schema_version (slot INT PRIMARY KEY, version INT NOT NULL)")
        row=conn.execute("SELECT version FROM deepeval_schema_version WHERE slot=1").fetchone()
        current=row[0] if row else 0
        if current>version:
            raise ValueError("DeepEval schema version exceeds supported version")
        for n in range(current+1,version+1):
            for ddl in split(migrations[n]):
                ddl=ddl.replace("INTEGER PRIMARY KEY AUTOINCREMENT","INT PRIMARY KEY AUTO_INCREMENT").replace('"order"',"`order`")
                refs=[]
                def foreign(m):
                    col,table=m.group(1,2)
                    refs.append(f"FOREIGN KEY ({col}) REFERENCES {table}(id) ON DELETE CASCADE")
                    return col+" INTEGER NOT NULL"
                ddl=re.sub(r"(\w+)\s+INTEGER NOT NULL REFERENCES (\w+)\(id\) ON DELETE CASCADE",foreign,ddl)
                if refs:
                    ddl=ddl.rsplit(")",1)[0]+", "+", ".join(refs)+")"
                ddl=re.sub(r"\b(confident_test_run_id|owner_type|parent_uuid|name)\s+TEXT\b",r"\1 VARCHAR(1024)",ddl)
                if ddl.startswith("CREATE INDEX IF NOT EXISTS "):
                    index=re.match(r"CREATE INDEX IF NOT EXISTS (\w+) ON (\w+)",ddl)
                    exists=conn.execute("SELECT COUNT(*) FROM information_schema.statistics WHERE table_schema=DATABASE() AND index_name=%s AND table_name=%s",index.group(1,2)).fetchone()[0]
                    if exists:
                        continue
                    ddl=ddl.replace("CREATE INDEX IF NOT EXISTS","CREATE INDEX",1)
                conn.execute(ddl)
            conn.execute("INSERT INTO deepeval_schema_version(slot,version) VALUES (1,%s) ON DUPLICATE KEY UPDATE version=VALUES(version)",(n,))
            conn.raw.commit()
        return conn
    except BaseException:
        conn.close()
        raise
