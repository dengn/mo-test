"""MatrixOne specialization of langgraph-checkpoint-mysql's synchronous saver."""
from langgraph.checkpoint.mysql.pymysql import PyMySQLSaver
from langgraph.checkpoint.mysql.utils import mysql_mariadb_branch

def values_upsert(statement, columns):
    source=statement.replace(mysql_mariadb_branch("AS new",""),"")
    for column in columns:
        quoted="`blob`" if column=="blob" else column
        source=source.replace(mysql_mariadb_branch("new."+column,"VALUE("+quoted+")"),"VALUES("+quoted+")")
    return source

class MatrixOneSaver(PyMySQLSaver):
    UPSERT_CHECKPOINTS_SQL=values_upsert(PyMySQLSaver.UPSERT_CHECKPOINTS_SQL,("checkpoint","metadata"))
    UPSERT_CHECKPOINT_WRITES_SQL=values_upsert(PyMySQLSaver.UPSERT_CHECKPOINT_WRITES_SQL,("channel","type","blob"))
