"""Measure completed application lifecycles under concurrent independent tenant starts."""
import argparse,hashlib,json,os,re,signal,subprocess,sys,time
from datetime import datetime,timezone
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"results"
def record(path,value):
    tmp=path.with_suffix(".tmp");tmp.write_text(json.dumps(value,indent=2,ensure_ascii=False,default=str));tmp.replace(path)
def working_set():
    c=Path("/sys/fs/cgroup")
    inactive=int(dict(s.split() for s in (c/"memory.stat").read_text().splitlines())["inactive_file"])
    return int((c/"memory.current").read_text())-inactive
def worker(project,db,path,proof):
    import asyncio,importlib,pymysql
    assert re.fullmatch(r'life_[a-z0-9_]+',db)
    reference=json.loads(proof.read_text())
    import go_lifecycle
    native=project in {"katib","kfp","ragflow"}
    base=db
    if native:db=go_lifecycle.physical_name(project,base)
    with pymysql.connect(host="127.0.0.1",port=16001,user="root",password="111",autocommit=True) as c,c.cursor() as cursor:
        cursor.execute("select version()")
        assert cursor.fetchone()[0]==json.loads((OUT/"main-live-verified.json").read_text())["version"]
        cursor.execute(f"create database `{db}`")
    if native:
        data=go_lifecycle.run(project,base,db,path)
        expected=go_lifecycle.oracle(project,reference)
    else:
        case=importlib.import_module("component_"+project)
        data=asyncio.run(case.exercise("matrixone+asyncmy://root:111@127.0.0.1:16001/"+db,path,"matrixone"))
        expected=reference["result"]
    from native_tables import audit_schema
    physical=audit_schema(db)
    normal=json.loads(json.dumps(data,default=str))
    assert normal==expected,"lifecycle differs from previously verified application oracle"
    record(path/"receipt.json",{"db":db,"table_counts":physical["table_counts"],"digest":hashlib.sha256(json.dumps(normal,sort_keys=True,ensure_ascii=False).encode()).hexdigest()})
def ramp(project,proof):
    statement=json.loads(proof.read_text())
    tag=statement["build"][:8];folder=OUT/f"lifecycle_{project}_{tag}"
    folder.mkdir()
    env=dict(os.environ,TIKTOKEN_CACHE_DIR=str(ROOT/"cache/one-api-tokenizers"),MEM0_TELEMETRY="false",AGNO_TELEMETRY="false",
             OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",HF_HUB_OFFLINE="1")
    env.update(XDG_CACHE_HOME=str(ROOT.parent/"cache"),LANGFLOW_CACHE_DIR=str(ROOT.parent/"cache/langflow"),LANGFLOW_DO_NOT_TRACK="true")
    if project in {"superagi","streamer","raggenie","xagent"}:env["PYTHONPATH"]=str(ROOT/"sources"/project)
    env["PYTHONPATH"]=os.pathsep.join(filter(None,[str(ROOT.parent/"matrixone-sqlalchemy"),env.get("PYTHONPATH")]))
    envname="venv" if project in {"katib","ragflow","kfp"} else project+"-venv"
    base=ROOT/envname/"bin/python"
    levels=[];best=0;stalls=0
    for width in (1,2,4,8,16,32,64):
        sample=[];start=time.monotonic();max_mem=working_set()
        for i in range(width):
            db=f"life_{project}_{tag}_{width}_{i}"
            d=folder/f"{width}-{i}";d.mkdir()
            with (d/"log").open("wb") as f:
                child=subprocess.Popen([str(base),__file__,"worker",project,db,str(d),str(proof)],env=dict(env,LANGFLOW_CONFIG_DIR=str(d/"config"),MEM0_DIR=str(d/"mem0-home")),stdout=f,stderr=f,start_new_session=True)
            sample.append((child,d,time.monotonic()))
        remaining=list(sample);results=[];stop=None
        while remaining:
            now=time.monotonic();max_mem=max(max_mem,working_set());v=os.statvfs(folder)
            if max_mem>12*2**30:stop="12 GiB working set"
            if v.f_bavail*v.f_frsize<2*2**30:stop="2 GiB disk reserve"
            if now-start>150:stop="150 second level budget"
            for child,d,began in remaining.copy():
                if child.poll() is None:
                    if stop:
                        try:os.killpg(child.pid,signal.SIGTERM)
                        except ProcessLookupError:pass
                    else:continue
                try:code=child.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid,signal.SIGKILL);code=child.wait()
                error=None
                if code!=0:
                    error=(d/"log").read_text(errors="replace").splitlines()[-4:]
                results.append({"worker":d.name,"seconds":time.monotonic()-began,"exit":code,"verified":code==0 and (d/"receipt.json").is_file(),"error":error})
                remaining.remove((child,d,began))
            time.sleep(.1)
        elapsed=time.monotonic()-start
        successes=sum(x["verified"] for x in results)
        rate=successes/elapsed
        stalls=stalls+1 if width>=4 and rate<=1.05*best else 0
        best=max(best,rate)
        if not stop and successes!=width:stop="application or database error"
        if not stop and stalls>=2:stop="two increases under 5% of peak throughput"
        levels.append(dict(clients=width,verified=successes,seconds=elapsed,lifecycles_s=rate,peak_working_set_bytes=max_mem,stop=stop,workers=results))
        record(folder/"levels.json",levels)
        if stop:break
    record(folder/"summary.json",dict(project=project,sha=statement["build"],profile="concurrent isolated database provisioning, real app lifecycle and cold validation; process startup included",total=sum(l["verified"] for l in levels),boundary=levels[-1]["stop"] or "64 clients",best_lifecycles_s=best))
if __name__=="__main__":
    if sys.argv[1]=="worker":worker(sys.argv[2],sys.argv[3],Path(sys.argv[4]),Path(sys.argv[5]))
    else:ramp(sys.argv[2],Path(sys.argv[3]))
