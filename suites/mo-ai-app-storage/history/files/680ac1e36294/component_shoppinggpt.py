"""Exercise the real ShoppingGPT product search chain using a deterministic model response."""
import os
import sqlite3
import sys
from pathlib import Path
from unittest.mock import patch

from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """ShoppingGPT product-search tool with recorded model SQL over its shipped 30-product catalog; ranking, Unicode, filtered reads and reconnect."""
    source = Path(__file__).resolve().parents[1] / "sources/shoppinggpt"
    sys.path.insert(0, str(source))
    os.environ.update(GOOGLE_API_KEY="local-test-only", LANGCHAIN_TRACING_V2="false")
    os.environ["SHOPPINGGPT_PRODUCTS_PATH"] = str(source / "data/products.db")
    if kind == "matrixone":
        import pymysql
        target = make_url(url)
        os.environ["SHOPPINGGPT_MATRIXONE_URL"] = target.set(drivername="mysql").render_as_string(hide_password=False)
        with sqlite3.connect(f"file:{source}/data/products.db?mode=ro", uri=True) as catalog:
            rows = catalog.execute("SELECT * FROM products ORDER BY product_code").fetchall()
        with pymysql.connect(host=target.host, port=target.port, user=target.username, password=target.password,
                             database=target.database, autocommit=True) as conn, conn.cursor() as cur:
            cur.execute("CREATE TABLE products(product_code VARCHAR(40) PRIMARY KEY,product_name VARCHAR(255),material VARCHAR(255),size VARCHAR(255),color VARCHAR(255),brand VARCHAR(255),gender VARCHAR(255),stock_quantity INT,price BIGINT)")
            cur.executemany("INSERT INTO products VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",rows)
    else:
        os.environ.pop("SHOPPINGGPT_MATRIXONE_URL", None)
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda
    from shoppinggpt.tool import product_search as shop
    def ask(question, sql):
        def reply(prompt):
            assert question in prompt.to_string()
            return AIMessage(content=sql)
        with patch.object(shop, "ChatGoogleGenerativeAI", return_value=RunnableLambda(reply)):
            return shop.product_search_tool.invoke({"input":question})
    stock = ask("Which products are in stock?", "SELECT product_code, stock_quantity, price FROM products WHERE stock_quantity>0 ORDER BY price DESC, product_code LIMIT 4")
    assert isinstance(stock, list) and len(stock)==4
    price = ask("Name and price for P001", "SELECT product_name, price FROM products WHERE product_code='P001'")
    assert price==[{"product_name":"Áo sơ mi trắng","price":350000}],price
    with shop.ProductDataLoader(shop.DATA_PRODUCT_PATH) as reader:
        single=reader.execute_query("SELECT product_name FROM products WHERE product_code=?",("P001",))
        assert single==[{"product_name":"Áo sơ mi trắng"}],single
        count=reader.execute_query("SELECT count(*) AS n FROM products")
        assert count==[{"n":30}],count
    return {"ranked":stock,"item":price,"cold":single,"catalog":count}
