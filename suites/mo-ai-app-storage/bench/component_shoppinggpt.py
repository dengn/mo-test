"""Exercise the real ShoppingGPT product search chain using a deterministic model response."""
import csv
import os
import shutil
import sys
from pathlib import Path
from unittest.mock import patch

from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """Apply the shipped CSV through the catalog importer and check duplicate imports, failed updates and product-search results after reconnect against the shipped SQLite catalog."""
    source = Path(__file__).resolve().parents[1] / "sources/shoppinggpt"
    sys.path.insert(0, str(source))
    os.environ.update(GOOGLE_API_KEY="local-test-only", LANGCHAIN_TRACING_V2="false")
    local = out/"catalog-copy.sqlite"
    os.environ["SHOPPINGGPT_PRODUCTS_PATH"] = str(local)
    if kind == "matrixone":
        target = make_url(url)
        os.environ["SHOPPINGGPT_MATRIXONE_URL"] = target.set(drivername="mysql").render_as_string(hide_password=False)
    else:
        os.environ.pop("SHOPPINGGPT_MATRIXONE_URL", None)
        shutil.copyfile(source/"data/products.db",local)
    from langchain_core.messages import AIMessage
    from langchain_core.runnables import RunnableLambda
    from shoppinggpt.tool import product_search as shop
    from shoppinggpt.catalog import create_catalog,import_products
    with (source/"data/products.csv").open(encoding="utf-8-sig",newline="") as f:
        rows=list(csv.DictReader(f))
    assert len(rows)==30
    with shop.ProductDataLoader(local) as catalog:
        create_catalog(catalog)
        for _ in range(2):assert import_products(catalog,rows)==30
        revised=dict(rows[0],product_name="已更新 🪶")
        assert import_products(catalog,[revised])==1
    lookup="SELECT product_name FROM products WHERE product_code=?"
    with shop.ProductDataLoader(local) as catalog:
        assert catalog.execute_query(lookup,("P001",))==[{"product_name":"已更新 🪶"}]
        try:import_products(catalog,[rows[0],dict(rows[1],product_code="")])
        except ValueError as error:assert str(error)=="product_code is required"
        else:raise AssertionError("Invalid import succeeded")
    with shop.ProductDataLoader(local) as catalog:
        retained=catalog.execute_query(lookup,("P001",))
        assert retained==[{"product_name":"已更新 🪶"}]
        assert import_products(catalog,rows[:1])==1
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
    return {"ranked":stock,"item":price,"cold":single,"catalog":count,"failed_import_retained":retained,"repeated_import_count":30}
