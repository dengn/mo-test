import os,sys
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Lumina's idempotency ledger used for local image draft actions. Verify exactly-once claims, TTL reclaims, stored results, releases and cold reads."""
    source=Path(__file__).resolve().parents[1]/"sources/lumina"
    sys.path.insert(0,str(source))
    data=out/("lumina-"+kind)
    (data/"memory").mkdir(parents=True)
    os.environ["LUMINA_DATA_DIR"]=str(data)
    from core import idempotency as ledger
    if kind=="sqlite":
        os.environ.pop("LUMINA_MATRIXONE_LEDGER_URL",None)
        ledger.LEDGER_PATH=str(data/"memory/ledger.db")
    else:
        os.environ["LUMINA_MATRIXONE_LEDGER_URL"]=make_url(url).set(drivername="matrixone+pymysql").render_as_string(hide_password=False)
    key=ledger.make_request_id("draft","绘图",{"w":32})
    assert ledger.claim(key) and not ledger.claim(key)
    assert ledger.claim(key,ttl_hours=-1)
    ledger.release(key)
    assert ledger.check(key) is None
    assert ledger.claim(key)
    ledger.record(key,"完成")
    if kind=="matrixone":
        from core.matrixone_idempotency import engine
        engine(os.environ["LUMINA_MATRIXONE_LEDGER_URL"]).dispose()
        engine.cache_clear()
    assert ledger.check(key)=="完成" and ledger.check(key,ttl_hours=-1) is None
    return {"stored":ledger.check(key),"duplicate":ledger.claim(key),"key":key}
