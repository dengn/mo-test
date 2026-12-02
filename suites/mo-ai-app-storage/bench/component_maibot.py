import os,sys
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url,out,kind):
    """MaiBot host registry. Register two bots, record startup/restart state, rename and remove through its regular workspace registry, reopen and verify."""
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"sources/maibot"))
    from src.host.registry import Registry
    if kind=="matrixone":
        os.environ["MAIBOT_MATRIXONE_REGISTRY_URL"]=make_url(url).set(drivername="matrixone+pymysql").render_as_string(hide_password=False)
    else:
        os.environ.pop("MAIBOT_MATRIXONE_REGISTRY_URL",None)
    folder=out/("host-"+kind)
    folder.mkdir()
    registry=Registry(folder)
    assert not registry.exists()
    registry.create()
    ids=["a"*32,"b"*32]
    for i,key in enumerate(ids):
        registry.add_bot("助理"+str(i),folder/"bots"/str(i),owned=True,initialization="initializing",bot_id=key)
        registry.set_initialization(key,"initialized")
    registry.rename_bot(ids[0],"工作助理")
    registry.set_restart_policy(ids[0],"never")
    registry.set_desired_state(ids[0],"stopped")
    registry.remove_bot(ids[1])
    if registry.remote:
        registry.remote.engine.dispose()
    registry=Registry(folder)
    assert registry.exists()
    bots=registry.list_bots()
    result=[[b.bot_id,b.name,b.directory.relative_to(folder).as_posix(),b.initialization,b.desired_state,b.restart_policy] for b in bots]
    assert result==[[ids[0],"工作助理","bots/0","initialized","stopped","never"]]
    try:
        registry.get_bot(ids[1])
    except KeyError:
        pass
    else:
        raise AssertionError("Removed bot still present")
    if registry.remote:
        registry.remote.engine.dispose()
    return result
