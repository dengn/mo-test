"""Build RPC drivers against the same pinned Go application sources used for functional tests."""
from pathlib import Path
import subprocess,sys,os,tempfile,json
root=Path(__file__).resolve().parents[1]
key=sys.argv[1]
if key not in {"katib","kfp","ragflow"}:raise ValueError(key)
source=(root/"sources"/key).resolve()
bin=root/"bins"/(key+"-workload")
if key in {"katib","kfp"}:
    subprocess.run(["go","build","-mod=readonly","-buildvcs=false","-o",bin,root/"bench/native_workload_rpc.go",root/("bench/"+key+"_rpc.go")],cwd=source,check=True)
else:
    with tempfile.TemporaryDirectory(prefix="ragflow-dao-") as scratch:
        tmp=Path(scratch)
        common=tmp/"rpc_test.go";common.write_text((root/"bench/native_workload_rpc.go").read_text().replace("package main","package dao",1))
        dao=source/"internal/dao"
        overlay=tmp/"overlay.json";overlay.write_text(json.dumps({"Replace":{str(dao/"mo_rpc_workload_test.go"):str(common),str(dao/"mo_rpc_chat_workload_test.go"):str(root/"bench/ragflow_rpc_test.go")}}))
        subprocess.run([str(source/"build.sh"),"--test","-overlay",str(overlay),"-c","-o",bin,"./internal/dao"],cwd=source,check=True)
