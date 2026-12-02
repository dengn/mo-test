"""Index DDL for MySQL-wire backends without CREATE INDEX IF NOT EXISTS."""

def maintain_index(connection, table, name, columns, *, present):
    quote = connection.ops.quote_name
    with connection.cursor() as cursor:
        cursor.execute("SHOW INDEX FROM " + quote(table))
        names = {row[2] for row in cursor.fetchall()}
        if present and name not in names:
            fields = ", ".join(quote(field) for field in columns)
            cursor.execute(f"CREATE INDEX {quote(name)} ON {quote(table)} ({fields})")
        elif not present and name in names:
            cursor.execute(f"DROP INDEX {quote(name)} ON {quote(table)}")
