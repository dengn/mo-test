import sys
from dataclasses import asdict
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """Semantica ExtractionCache persists typed NER results, verifies parameter-derived keys, LRU eviction, expiry, namespace isolation and reopened results."""
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"sources/semantica"))
    from semantica.semantic_extract.cache import ExtractionCache, SqliteCacheBackend
    from semantica.semantic_extract.types import Entity
    def backend():
        if kind=="sqlite":
            return SqliteCacheBackend(make_url(url).database,max_size=2)
        from semantica.semantic_extract.matrixone_cache import MatrixOneCacheBackend
        return MatrixOneCacheBackend(make_url(url).set(drivername="matrixone+pymysql"),max_size=2)
    db=backend()
    cache=ExtractionCache(backend=db)
    entities=[Entity("上海","地点",0,2,0.95,{"source":"dataset"})]
    cache.set("entities","doc-a",entities,model="fixture")
    cache.set("entities","doc-b",["second"])
    assert cache.get("entities","doc-a",model="fixture")==entities
    cache.set("entities","doc-c",["third"])
    assert cache.get("entities","doc-b") is None
    cache.set("relations","doc-a",{"name":"located"})
    cache.ttl=0
    cache.set("triplets","expired",["lost"])
    assert cache.get("triplets","expired") is None
    db.close()
    db=backend()
    cache=ExtractionCache(backend=db)
    cold=cache.get("entities","doc-a",model="fixture")
    assert cold==entities and cache.get("entities","doc-a",model="other") is None
    assert cache.get("relations","doc-a")=={"name":"located"}
    cache.clear("relations")
    assert cache.get("relations","doc-a") is None
    size=cache.get_stats()["entities"]
    assert size["size"]==2
    db.close()
    return {"entities":[asdict(e) for e in cold],"size":size}
