"""Keep large agent tool responses in the MySQL-family storage backend."""
from alembic import op

revision = "6e9c013e68bb"
down_revision = "9270eb5a8475"
branch_labels = None
depends_on = None


def upgrade():
    if op.get_context().dialect.name != "mysql":
        return
    statement = "ALTER TABLE agent_execution_feeds MODIFY COLUMN feed LONGTEXT NULL"
    if op.get_context().as_sql:
        op.execute(statement)
        return
    db = op.get_bind()
    column = "SELECT data_type FROM information_schema.columns WHERE table_schema=DATABASE() AND table_name='agent_execution_feeds' AND column_name='feed'"
    if db.exec_driver_sql(column).scalar_one().lower() == "text":
        op.execute(statement)


def downgrade():
    if op.get_context().dialect.name != "mysql":
        return
    if op.get_context().as_sql:
        raise RuntimeError("Online downgrade is required to verify existing feed sizes.")
    size = op.get_bind().exec_driver_sql("SELECT MAX(OCTET_LENGTH(feed)) FROM agent_execution_feeds").scalar_one()
    if size is not None and size > 65535:
        raise RuntimeError("A stored agent response exceeds the TEXT byte limit.")
    op.execute("ALTER TABLE agent_execution_feeds MODIFY COLUMN feed TEXT NULL")
