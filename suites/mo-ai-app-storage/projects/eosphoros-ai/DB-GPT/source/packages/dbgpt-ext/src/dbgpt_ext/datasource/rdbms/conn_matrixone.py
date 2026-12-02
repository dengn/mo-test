"""MatrixOne metadata and SQL datasource connector."""

from dataclasses import dataclass, field
from typing import Type

from dbgpt.core.awel.flow import TAGS_ORDER_HIGH, ResourceCategory, auto_register_resource
from dbgpt.datasource.rdbms.base import RDBMSDatasourceParameters
from dbgpt.util.i18n_utils import _

from .conn_mysql import MySQLConnector


@auto_register_resource(
    label=_("MatrixOne datasource"),
    category=ResourceCategory.DATABASE,
    tags={"order": TAGS_ORDER_HIGH},
    description=_("MatrixOne transactional and analytical database."),
)
@dataclass
class MatrixOneParameters(RDBMSDatasourceParameters):
    """Connect to a MatrixOne frontend over its MySQL protocol."""

    __type__ = "matrixone"
    driver: str = field(default="matrixone+pymysql")

    def create_connector(self) -> "MatrixOneConnector":
        return MatrixOneConnector.from_parameters(self)


class MatrixOneConnector(MySQLConnector):
    db_type = "matrixone"
    db_dialect = "mysql"
    driver = "matrixone+pymysql"

    @classmethod
    def param_class(cls) -> Type[RDBMSDatasourceParameters]:
        return MatrixOneParameters
