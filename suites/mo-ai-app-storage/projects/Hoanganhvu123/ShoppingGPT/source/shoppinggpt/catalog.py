"""Import a product CSV into the catalog used by the ShoppingGPT search tool."""
import argparse
import csv

from shoppinggpt.tool.product_search import ProductDataLoader


COLUMNS = ("product_code", "product_name", "material", "size", "color", "brand",
           "gender", "stock_quantity", "price")


def create_catalog(loader):
    code_type = "VARCHAR(191)" if loader.matrixone else "TEXT"
    text_type = "LONGTEXT" if loader.matrixone else "TEXT"
    fields = [f"product_code {code_type} PRIMARY KEY"]
    fields.extend(f"{column} {text_type}" for column in COLUMNS[1:-2])
    fields.extend(("stock_quantity BIGINT", "price BIGINT"))
    cursor = loader.conn.cursor()
    try:
        cursor.execute("CREATE TABLE IF NOT EXISTS products (" + ", ".join(fields) + ")")
    finally:
        cursor.close()


def import_products(loader, rows):
    """Insert or update the supplied catalog rows as one transaction."""
    db = loader.conn
    marker = "%s" if loader.matrixone else "?"
    insert = "INSERT INTO products (" + ", ".join(COLUMNS) + ") VALUES (" + ", ".join([marker] * len(COLUMNS)) + ")"
    if loader.matrixone:
        insert += " ON DUPLICATE KEY UPDATE " + ", ".join(f"{c}=VALUES({c})" for c in COLUMNS[1:])
    update = "UPDATE products SET " + ", ".join(f"{c}=?" for c in COLUMNS[1:]) + " WHERE product_code=?"
    cursor = db.cursor()
    count = 0
    try:
        if loader.matrixone:
            db.start_transaction()
        else:
            cursor.execute("BEGIN IMMEDIATE")
        for row in rows:
            values = [row[c] for c in COLUMNS]
            if not values[0]:
                raise ValueError("product_code is required")
            for index in (-2, -1):
                if values[index] is not None and values[index] != "":
                    values[index] = int(values[index])
                else:
                    values[index] = None
            if not loader.matrixone:
                # The SQLite catalog shipped with the app has no UNIQUE index on product_code.
                cursor.execute(update, [*values[1:], values[0]])
                if cursor.rowcount:
                    count += 1
                    continue
            cursor.execute(insert, values)
            count += 1
        db.commit()
        return count
    except BaseException:
        db.rollback()
        raise
    finally:
        cursor.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file")
    parser.add_argument("sqlite_path", help="SQLite catalog path when SHOPPINGGPT_MATRIXONE_URL is unset")
    args = parser.parse_args()
    with open(args.csv_file, newline="", encoding="utf-8-sig") as source, ProductDataLoader(args.sqlite_path) as catalog:
        create_catalog(catalog)
        print(import_products(catalog, csv.DictReader(source)))
