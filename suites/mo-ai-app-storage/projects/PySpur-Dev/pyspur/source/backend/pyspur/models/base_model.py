import re

from sqlalchemy import Table, event
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import declarative_base
from sqlalchemy.schema import CreateColumn

BaseModel = declarative_base()


def _uses_public_sequence(table):
    return table.metadata is BaseModel.metadata and "_intid" in table.c and "id" in table.c and table.c.id.computed is not None


def _sequence_name(table):
    return "pyspur_" + table.name + "_intid"


@event.listens_for(Table, "before_create")
def _create_id_sequence(table, connection, **kw):
    if getattr(connection.dialect, "is_matrixone", False) and _uses_public_sequence(table):
        sequence = connection.dialect.identifier_preparer.quote(_sequence_name(table))
        connection.exec_driver_sql(f"CREATE SEQUENCE IF NOT EXISTS {sequence} AS INT START WITH 1")


@event.listens_for(BaseModel, "before_insert", propagate=True)
def _allocate_public_id(mapper, connection, row):
    table = mapper.local_table
    if getattr(connection.dialect, "is_matrixone", False) and _uses_public_sequence(table) and row._intid is None:
        sequence = _sequence_name(table)
        row._intid = int(connection.exec_driver_sql(f"SELECT nextval('{sequence}')").scalar_one())


@compiles(CreateColumn, "mysql")
def _public_id_ddl(element, compiler, **kw):
    ddl = compiler.visit_create_column(element, **kw)
    column = element.element
    if not getattr(compiler.dialect, "is_matrixone", False) or not _uses_public_sequence(column.table):
        return ddl
    if column.name == "_intid":
        return ddl.replace(" AUTO_INCREMENT", "")
    if column.name == "id":
        prefix = re.fullmatch(r"'([A-Z]+)' \|\| _intid", str(column.computed.sqltext))
        if prefix:
            return ddl.replace(str(column.computed.sqltext), f"concat('{prefix[1]}', _intid)").replace(") NOT NULL", ") STORED NOT NULL")
    return ddl
