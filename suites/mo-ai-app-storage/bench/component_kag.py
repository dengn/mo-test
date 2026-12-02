import os,sys
from pathlib import Path
from sqlalchemy.engine import make_url
REFERENCE_BACKEND="diskcache"

async def exercise(url,out,kind):
    """KAG's CheckpointerManager creates two independent checkpoint scopes, overwrites progress and reopens the configured DiskCache or MatrixOne implementation before verifying keys, sizes and structured values."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/kag"))
    from kag.common.checkpointer import CheckpointerManager as Manager
    if kind=="matrixone":os.environ["KAG_CHECKPOINT_MATRIXONE_URL"]=make_url(url).set(drivername="mysql+pymysql").render_as_string(hide_password=False)
    def new(which):
        return Manager.get_checkpointer({"type":kind,"ckpt_dir":str(out/(kind+"-"+which))})
    a,b=new("first"),new("second")
    a.write_to_ckpt("part",{"done":[1],"name":"初稿"})
    a.write_to_ckpt("part",{"done":[1,2],"name":"终稿"})
    a.write_to_ckpt("next",{"remaining":7})
    b.write_to_ckpt("part",{"scope":"independent"})
    Manager.close()
    a,b=new("first"),new("second")
    try:
        assert a.size()==2 and b.size()==1
        assert sorted(a.keys())==["next","part"] and "next" in a and "next" not in b
        result=[a.read_from_ckpt("part"),a.read_from_ckpt("next"),b.read_from_ckpt("part")]
        assert result==[{"done":[1,2],"name":"终稿"},{"remaining":7},{"scope":"independent"}],result
        return result
    finally:Manager.close()
