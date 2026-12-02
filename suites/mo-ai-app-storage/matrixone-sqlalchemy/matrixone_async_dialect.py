from sqlalchemy import JSON
from sqlalchemy.dialects.mysql.base import MySQLDDLCompiler

class MatrixOneDDLCompiler(MySQLDDLCompiler):
    """MatrixOne permits native JSON literal defaults when supplied as expressions."""
    def get_column_default_string(self, column):
        expression=super().get_column_default_string(column)
        if expression is not None and isinstance(column.type,JSON) and expression.startswith("'"):
            return f"({expression})"
        return expression

from sqlalchemy.dialects.mysql.asyncmy import MySQLDialect_asyncmy
from sqlalchemy.dialects.mysql.base import MySQLTypeCompiler


class MatrixOneTypes(MySQLTypeCompiler):
    def visit_VARCHAR(self, type_, **kw):
        if type_.length is None:
            # MatrixOne requires an explicit length; this is its utf8mb4 maximum.
            return "VARCHAR(16383)"
        return super().visit_VARCHAR(type_, **kw)


class MatrixOneAsyncDialect(MySQLDialect_asyncmy):
    supports_statement_cache = True
    is_matrixone = True
    type_compiler_cls = MatrixOneTypes
    ddl_compiler = MatrixOneDDLCompiler

    def initialize(self, connection):
        super().initialize(connection)
        version = connection.exec_driver_sql("SELECT VERSION()").scalar_one()
        if "matrixone" not in version.lower():
            raise ValueError("matrixone+asyncmy requires a MatrixOne endpoint")
        self._requires_alias_for_on_duplicate_key = False
