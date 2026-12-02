from urllib.parse import unquote, urlsplit

def memory_database(url: str) -> dict:
    import pymysql
    pymysql.install_as_MySQLdb()
    parsed=urlsplit(url)
    if parsed.scheme not in {"matrixone","mysql"} or not parsed.path.strip("/"):
        raise ValueError("MAXKB_MATRIXONE_MEMORY_URL requires a MatrixOne database")
    return {"ENGINE":"django.db.backends.mysql","NAME":unquote(parsed.path[1:]),
            "HOST":parsed.hostname,"PORT":parsed.port or 6001,"USER":unquote(parsed.username or ""),
            "PASSWORD":unquote(parsed.password or ""),"OPTIONS":{"charset":"utf8mb4"}}


class MemoryRouter:
    def db_for_read(self, model, **hints):
        if model._meta.label_lower == "application.applicationlongtermmemory":
            return "long_term_memory"
        return None

    db_for_write = db_for_read

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == "long_term_memory":
            return app_label == "application" and model_name == "applicationlongtermmemory"
        return None


def configure_memory_database(databases, routers):
    import os
    url = os.getenv("MAXKB_MATRIXONE_MEMORY_URL")
    if url:
        databases["long_term_memory"] = memory_database(url)
        return ["application.matrixone_memory.MemoryRouter", *routers]
    return routers
