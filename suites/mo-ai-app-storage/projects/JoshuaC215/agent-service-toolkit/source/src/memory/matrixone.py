from langgraph.checkpoint.mysql.aio import AIOMySQLSaver
from langgraph.checkpoint.mysql.utils import mysql_mariadb_branch

from core.settings import settings


def _matrixone_upsert(statement, columns):
    """Use the existing VALUES row on the MatrixOne MySQL-wire backend."""
    statement=statement.replace(mysql_mariadb_branch("AS new",""),"")
    for name in columns:
        column="`blob`" if name=="blob" else name
        statement=statement.replace(mysql_mariadb_branch("new."+name,"VALUE("+column+")"),"VALUES("+column+")")
    return statement


class MatrixOneCheckpointSaver(AIOMySQLSaver):
    UPSERT_CHECKPOINTS_SQL=_matrixone_upsert(AIOMySQLSaver.UPSERT_CHECKPOINTS_SQL,("checkpoint","metadata"))
    UPSERT_CHECKPOINT_WRITES_SQL=_matrixone_upsert(AIOMySQLSaver.UPSERT_CHECKPOINT_WRITES_SQL,("channel","type","blob"))


def get_matrixone_saver():
    if not settings.MATRIXONE_URL:
        raise ValueError("MATRIXONE_URL is required for MatrixOne checkpoint storage")
    return MatrixOneCheckpointSaver.from_conn_string(settings.MATRIXONE_URL.get_secret_value())
