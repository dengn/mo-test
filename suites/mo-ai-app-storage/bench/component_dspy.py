import os
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """DSPy LM response cache. Store, update and reload Unicode responses with memory caching off and ignored request arguments."""
    os.environ["DSPY_CACHEDIR"]=str(out/"dspy-init")
    from dspy.clients.cache import Cache
    uri=make_url(url)
    kwargs=dict(enable_memory_cache=False,enable_disk_cache=True,disk_cache_dir=str(out/"responses"))
    if kind=="matrixone":kwargs["matrixone_url"]=uri.set(drivername="matrixone+pymysql").render_as_string(hide_password=False)
    c=Cache(**kwargs)
    def req(i,tag):return {"model":"local","prompt":"问题 "+str(i),"client_tag":tag}
    ignored=["client_tag"]
    for i in range(5):c.put(req(i,"a"),{"text":f"回复 {i} 🪶"},ignored)
    c.put(req(1,"b"),{"text":"更新"},ignored)
    c.disk_cache.close()
    c=Cache(**kwargs)
    answers=[c.get(req(i,"c"),ignored) for i in range(5)]
    assert answers==[{"text":"更新" if i==1 else f"回复 {i} 🪶"} for i in range(5)]
    assert c.get(req(7,"c"),ignored) is None
    c.disk_cache.close()
    return answers
