"""Check adapter wiring on two records. Kept separate from pressure evidence."""
import asyncio,json,sys,uuid,fcntl,os
from pathlib import Path
from app_sweep import build_adapter,create

async def check(project):
    root=Path(__file__).resolve().parents[1]
    guard=(root/"results/.endpoint-activity.lock").open("a")
    fcntl.flock(guard,fcntl.LOCK_SH)
    if (root/"results/continuing-on-new-main.json").exists():raise RuntimeError("Batch endpoint retired")
    ver=json.loads((root/"results/main-version.json").read_text())
    assert (Path("/proc")/str(ver["service_pid"])/"cmdline").read_bytes().split(b"\0")[0]==os.fsencode(ver["binary"])
    tag=json.loads((root/"results/main-live-verified.json").read_text())["sha"][:8]
    name="sweep_smoke_"+project+"_"+tag+"_"+uuid.uuid4().hex[:6]
    folder=root/"results"/name
    folder.mkdir()
    create(name)
    op,cold=await build_adapter(project,name,folder)
    await op("read",0)
    for index in range(2):await op("write",index)
    if hasattr(op,"read_record"):
        for index in (1,0):await op.read_record(index)
    await cold([0,1])
    (folder/"smoke.json").write_text(json.dumps(dict(project=project,records=2)))
if __name__=="__main__":asyncio.run(check(sys.argv[1]))
