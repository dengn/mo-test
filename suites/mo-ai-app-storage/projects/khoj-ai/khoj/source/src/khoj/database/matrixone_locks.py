from urllib.parse import unquote, urlsplit

def process_lock_database(url: str) -> dict:
    import pymysql
    pymysql.install_as_MySQLdb()
    parsed=urlsplit(url)
    if parsed.scheme not in {"matrixone","mysql"} or not parsed.path.strip("/"):
        raise ValueError("KHOJ_MATRIXONE_PROCESS_LOCK_URL requires a MatrixOne database")
    return {"ENGINE":"django.db.backends.mysql","NAME":unquote(parsed.path[1:]),
            "HOST":parsed.hostname,"PORT":parsed.port or 6001,"USER":unquote(parsed.username or ""),
            "PASSWORD":unquote(parsed.password or ""),"OPTIONS":{"charset":"utf8mb4"}}


class ProcessLockRouter:
    def db_for_read(self, model, **hints):
        if model._meta.label_lower == "database.processlock":
            return "process_locks"
        return None

    db_for_write = db_for_read

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == "process_locks":
            return app_label == "database" and model_name == "processlock"
        return None
