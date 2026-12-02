from sqlalchemy.dialects.mysql.pymysql import MySQLDialect_pymysql
from matrixone_async_dialect import MatrixOneDDLCompiler, MatrixOneTypes


class MatrixOneDialect(MySQLDialect_pymysql):
    """MySQL wire protocol with MatrixOne's VALUES(column) upsert grammar."""

    supports_statement_cache = True
    is_matrixone = True
    type_compiler_cls = MatrixOneTypes
    ddl_compiler = MatrixOneDDLCompiler

    def initialize(self, connection):
        super().initialize(connection)
        version = connection.exec_driver_sql("SELECT VERSION()").scalar_one()
        if "matrixone" not in version.lower():
            raise ValueError("matrixone+pymysql requires a MatrixOne endpoint")
        self._requires_alias_for_on_duplicate_key = False
