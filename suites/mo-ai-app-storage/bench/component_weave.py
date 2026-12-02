import os,json
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Weave trace-client cache factory. Exercise memory eviction, persisted binary and text responses, invalidation and cold reads."""
    os.environ["WANDB_MODE"]="offline"
    os.environ["WEAVE_DISABLED"]="true"
    uri=make_url(url)
    if kind=="matrixone":os.environ["WEAVE_MATRIXONE_TRACE_CACHE_URL"]=uri.set(drivername="matrixone+pymysql").render_as_string(hide_password=False)
    else:os.environ.pop("WEAVE_MATRIXONE_TRACE_CACHE_URL",None)
    from weave.trace_server_bindings.caching_middleware_trace_server import create_memory_disk_cache
    def open_cache():return create_memory_disk_cache(str(out/"trace-reference"),size_limit=1024*1024,memory_size=1)
    c=open_cache()
    for i in range(4):c.put("span-"+str(i),f"评估 {i} 🪶")
    sample=bytes([0,1,127,255])
    c.put("binary-file",sample)
    assert c.get("binary-file")==sample
    c.put("dataset/file",'{"content":"AAF/"}')
    c.delete("span-0")
    c.put("span-0","更新后的轨迹")
    c.delete("span-2")
    c.close()
    c=open_cache()
    strings=[c.get("span-"+str(i)) for i in range(4)]
    blob=c.get("binary-file")
    expected=sample if kind=="matrixone" else None
    assert blob==expected,(blob,expected)
    (out/(kind+"-binary.json")).write_text(json.dumps({"hot_hex":sample.hex(),"cold_hex":None if blob is None else blob.hex()}))
    c.delete("binary-file")
    encoded=c.get("dataset/file")
    assert strings==["更新后的轨迹","评估 1 🪶",None,"评估 3 🪶"] and encoded=='{"content":"AAF/"}',(strings,encoded)
    assert set(c.keys())=={"span-0","span-1","span-3","dataset/file"}
    c.close()
    return {"trace":strings,"file_response":encoded}
