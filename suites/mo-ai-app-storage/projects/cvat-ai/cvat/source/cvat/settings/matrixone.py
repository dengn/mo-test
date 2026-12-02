# SPDX-License-Identifier: MIT
from urllib.parse import unquote, urlsplit

def database_config(url: str) -> dict:
    import pymysql
    pymysql.install_as_MySQLdb()
    parsed=urlsplit(url)
    if parsed.scheme not in {"matrixone","mysql"} or not parsed.path.strip("/"):
        raise ValueError("CVAT_MATRIXONE_URL requires a MatrixOne database")
    return {"ENGINE":"django.db.backends.mysql","NAME":unquote(parsed.path[1:]),
            "HOST":parsed.hostname,"PORT":parsed.port or 6001,"USER":unquote(parsed.username or ""),
            "PASSWORD":unquote(parsed.password or ""),"OPTIONS":{"charset":"utf8mb4"}}
