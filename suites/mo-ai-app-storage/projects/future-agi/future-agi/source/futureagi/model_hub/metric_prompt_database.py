from urllib.parse import unquote, urlsplit

ALIAS = "metric_prompt_checks"
MODEL = "model_hub.promptchecker"


class MetricPromptRouter:
    def db_for_read(self, model, **hints):
        return ALIAS if model._meta.label_lower == MODEL else None

    db_for_write = db_for_read

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if db == ALIAS:
            return (app_label, model_name) == ("model_hub", "promptchecker")
        return None


def configure_prompt_checks(databases, routers, target):
    import pymysql

    url = urlsplit(target)
    if url.scheme != "matrixone" or not url.hostname or not url.path.strip("/"):
        raise ValueError("Expected a MatrixOne URL with a database name")
    pymysql.install_as_MySQLdb()
    databases[ALIAS] = {
        "ENGINE": "django.db.backends.mysql",
        "NAME": unquote(url.path[1:]),
        "USER": unquote(url.username or ""),
        "PASSWORD": unquote(url.password or ""),
        "HOST": url.hostname,
        "PORT": url.port or 6001,
        "OPTIONS": {"charset": "utf8mb4"},
    }
    routers.insert(0, "model_hub.metric_prompt_database.MetricPromptRouter")
