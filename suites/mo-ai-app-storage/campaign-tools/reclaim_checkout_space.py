"""Release materialized Git blobs from retired native trees and documentation of this campaign's checkouts."""
import datetime
import fcntl
import hashlib
import gzip
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

BASE=Path(__file__).resolve().parents[1]
GIT_ENV=dict(os.environ,GIT_NO_LAZY_FETCH="1",GIT_TERMINAL_PROMPT="0")
DOCS=("docs","doc","images","screenshots","website","website-docs","docs-site")
NATIVE=("pkg","test","docs","cmd","optools")


def git(tree,*args,data=None,check=True):
    return subprocess.run(["git","-C",str(tree),*args],env=GIT_ENV,input=data,capture_output=True,check=check)


def atomic(path,data):
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as f:
        f.write(json.dumps(data,indent=2,ensure_ascii=False).encode())
    Path(f.name).replace(path)


def inventory(tree,allow,managed):
    active=git(tree,"config","--bool","core.sparseCheckout",check=False)
    if active.stdout.strip()==b"true" and not managed:return []
    dirs=[]
    for name in allow:
        path=tree/name
        if not path.is_dir() or path.is_symlink():continue
        if git(tree,"diff","HEAD","--name-only","-z","--",name).stdout:continue
        if any(git(tree,"ls-files","-z","--others",*mode,"--exclude-standard","--",name).stdout for mode in ([],["--ignored"])):continue
        dirs.append(name)
    if not dirs:return []
    raw=git(tree,"ls-files","--stage","-z","--",*dirs).stdout
    entries=[]
    for record in raw.split(b"\0"):
        if not record:continue
        head,relative=record.split(b"\t",1)
        mode,oid,stage=head.decode().split()
        if mode not in ("100644","100755","120000") or stage!="0":return []
        name=os.fsdecode(relative)
        entries.append((mode,oid,name))
    return entries


def compact(tree,allow,dest,prior=None):
    managed=prior is not None
    entries=inventory(tree,allow,managed)
    if not entries:return 0
    sha=git(tree,"rev-parse","HEAD").stdout.decode().strip()
    assert len(sha)==40
    oids=sorted({oid for _,oid,_ in entries})
    blobs=git(tree,"cat-file","--batch-check=%(objectname) %(objecttype) %(objectsize)",data=("\n".join(oids)+"\n").encode()).stdout.decode().splitlines()
    sizes={}
    for oid,line in zip(oids,blobs,strict=True):
        seen,kind,size=line.split()
        assert seen==oid and kind=="blob"
        sizes[oid]=int(size)
    bytes_on_disk=0
    for mode,oid,name in entries:
        p=tree/name;info=p.lstat()
        if mode=="120000":
            assert stat.S_ISLNK(info.st_mode)
            content=os.fsencode(os.readlink(p))
            digest=hashlib.sha1(b"blob "+str(len(content)).encode()+b"\0"+content)
        else:
            assert stat.S_ISREG(info.st_mode) and info.st_size==sizes[oid]
            digest=hashlib.sha1(b"blob "+str(info.st_size).encode()+b"\0")
            with p.open("rb") as f:
                while data:=f.read(1<<20):digest.update(data)
        assert digest.hexdigest()==oid, str(p)
        if info.st_nlink==1:bytes_on_disk+=512*info.st_blocks
    if bytes_on_disk<8*(1<<20):return 0
    names=sorted(n for n in allow if any(p==n or p.startswith(n+"/") for _,_,p in entries))
    if managed:
        old=json.loads(prior.read_text())
        assert old["tree"]==str(tree) and old["commit"]==sha
        previous_patterns=git(tree,"sparse-checkout","list").stdout.decode().splitlines()
        assert set(previous_patterns)=={"/*",*["!/"+d+"/" for d in old["excluded"]]}
        names=sorted(set(names+old["excluded"]))
    # Keep every other directory, ignored build output and any modified source files.
    patterns=["/*",*["!/"+d+"/" for d in names]]
    receipt=dict(tree=str(tree),commit=sha,excluded=names,verified_blobs=len(oids),verified_files=len(entries),
                 bytes_in_singly_linked_files=bytes_on_disk,manifest_sha256=hashlib.sha256(
                     "\n".join(f"{mode} {oid} {p}" for mode,oid,p in entries).encode()).hexdigest(),
                 restore=["git","-C",str(tree),"sparse-checkout","disable"],
                 basis="all omitted working files matched locally present Git blob objects; no untracked or ignored files in these paths")
    atomic(dest.with_suffix(".planned.json"),receipt)
    git(tree,"sparse-checkout","set","--no-cone","--stdin",data=("\n".join(patterns)+"\n").encode())
    assert all(not os.path.lexists(tree/name) for _,_,name in entries)
    assert git(tree,"rev-parse","HEAD").stdout.decode().strip()==sha
    assert git(tree,"diff","HEAD","--name-only","-z","--",*names).stdout==b""
    atomic(dest,receipt)
    return bytes_on_disk


def archive_superseded_build(stage,receipts):
    tree=stage/"sources/matrixone-main"
    service=tree/"mo-service"
    if not service.is_file():return
    advance=(stage/"results/launch.log").read_text()
    assert "before service rollover" in advance and not (stage/"results/main-live-verified.json").exists()
    assert stage!=(BASE/"current-batch").resolve()
    sha=git(tree,"rev-parse","HEAD").stdout.decode().strip()
    assert stage.name=="batch-"+sha[:8]
    for p in Path("/proc").glob("[0-9]*/exe"):
        try:exe=os.readlink(p)
        except (PermissionError,FileNotFoundError,ProcessLookupError):continue
        if exe==str(service):return
    dest=stage/"results/superseded-mo-service.gz"
    if dest.exists():return
    info=service.stat()
    temp=dest.with_suffix(".part")
    digest=hashlib.sha256()
    with service.open("rb") as reader,gzip.open(temp,"wb",compresslevel=3) as output:
        while block:=reader.read(1<<20):
            digest.update(block);output.write(block)
    with gzip.open(temp,"rb") as restored:
        assert hashlib.file_digest(restored,"sha256").hexdigest()==digest.hexdigest()
    latest=service.stat()
    assert (latest.st_ino,latest.st_size,latest.st_mtime_ns)==(info.st_ino,info.st_size,info.st_mtime_ns)
    temp.replace(dest)
    record=dict(commit=sha,original=str(service),compressed=str(dest),bytes=latest.st_size,archive_bytes=dest.stat().st_size,
              original_mode=stat.S_IMODE(latest.st_mode),sha256=digest.hexdigest(),classification="upstream main advanced before service launch",
              restore="decompress the gzip archive into the original path and restore the recorded mode")
    atomic(receipts/"superseded-binary.json",record)
    service.unlink()

def main():
    active=(BASE/"current-batch").resolve()
    out=active/"results";receipt=out/"checkout-space";receipt.mkdir(exist_ok=True)
    target=int(16.75*(1<<30))
    if shutil.disk_usage(BASE).free>=target:return
    ledger=json.loads((out/"100-project-adaptations.json").read_text())
    sys.path.insert(0,str(active/"bench"))
    from project_catalog import names
    names_to_repos={key:value.lower() for key,value in names.items()}
    # Source is always available at its exact upstream commit in the local Git object database.
    allowed_repos={row["project"].lower() for row in ledger}
    candidates=[]
    for archived in sorted(BASE.glob("batch-*/results/retired-native-archive.json")):
        old=archived.parent.parent
        if old==active:continue
        tree=old/"sources/matrixone-main"
        meta=json.loads((old/"results/main-version.json").read_text())
        running=Path("/proc")/str(meta["service_pid"])/"cmdline"
        if running.is_file() and running.read_bytes().split(b"\0")[0]==os.fsencode(meta["binary"]):continue
        if git(tree,"rev-parse","HEAD").stdout.decode().strip()!=meta["commit"]:continue
        candidates.append((old.name,tree,NATIVE))
    skipped=BASE/"batch-a277d62e"
    skipped_tree=skipped/"sources/matrixone-main"
    if (skipped/"results/head-advance.log").exists() and skipped_tree.is_dir() and skipped!=active and not (skipped/"results/main-live-verified.json").exists():
        head=git(skipped_tree,"rev-parse","HEAD").stdout.decode().strip()
        assert skipped.name=="batch-"+head[:8] and head in (skipped/"results/requested-main.txt").read_text()
        candidates.append((skipped.name,skipped_tree,NATIVE))
    root=BASE/"sources"
    dirs=sorted((d for d in root.iterdir() if d.is_dir() and not d.is_symlink() and (d/".git").exists()),key=lambda d:d.name)
    for tree in dirs:
        if names_to_repos.get(tree.name) not in allowed_repos and tree.name!="mlflow":continue
        excludes=list(DOCS)
        if tree.name=="promptfoo":excludes.append("site")
        candidates.append(("docs-"+tree.name,tree,excludes))
    # These two paths contain deployment CLI archives and upstream documentation.
    # Their runtime storage adapters and their application dependencies stay materialized.
    candidates.extend([("deployment-cli-holmesgpt",root/"holmesgpt",("bin/go-cve-rebuild",)),
                       ("documentation-khoj",root/"khoj",("documentation",))])
    # Fixtures, example datasets and UI assets are outside these database paths.
    examples = {
        "orkas": ("test/fixtures/connectors","resources/demo","resources/app-ui"),
        "langroid": ("examples",), "promptfoo": ("examples",), "kag": ("_static","kag/examples"),
        "dbgpt": ("examples","assets"), "zenml": ("examples",), "mlflow": ("examples",),
        "mem0": ("server/dashboard/public/images",), "evidently": ("examples",),
        "futureagi": ("frontend/public/assets/images",), "cognee": ("assets",), "xagent": ("assets",),
        "label-studio": ("web/libs/editor/images","web/libs/editor/src/examples"),
    }
    for key, paths in examples.items():
        if (root/key/".git").exists():
            candidates.append(("examples-"+key,root/key,paths))
    for key, paths in {"hayhooks":("docs",),"streamer":("doc",),"gruai":("docs",),
                       "promptfoo":("site/static/img/docs","examples")}.items():
        tree=(active/"sources"/key).resolve()
        if tree.is_relative_to(BASE) and tree.parent!=root and (tree/".git").exists():
            candidates.append(("adapted-docs-"+key,tree,paths))
    # These are compiled browser assets and optional corpus/demo files. The tested
    # storage modules do not import them. Each omitted blob remains in its Git store.
    assets={
        "dbgpt":("packages/dbgpt-app/src/dbgpt_app/static/old_web","packages/dbgpt-app/src/dbgpt_app/static/web"),
        "kag":("kag/open_benchmark",),
        "xagent":("XAgentWeb/src/assets",),
        "label-studio":("web/libs/editor/public/files",),
        "vane":(".assets",),
        "futureagi":("frontend/public/assets/readme",),
        "xsafeclaw":("frontend/public/Map-opensorce","src/xsafeclaw/static/Map-opensorce"),
        "cognee":("cognee-frontend/public/videos",),
        "bisheng":("src/frontend",),
        "langflow":("src/frontend",),
        "maxkb":("ui/src/styles",),
        "lmnr":("frontend/public",),
        "privategpt":("tests/components/readers/files",),
        "graphiti":("tests/evals/data",),
        "paperqa":("tests/stub_data",),
        "deeptutor":("web/public",),
        "mlflow":("mlflow/server/js/src",),

    }
    for key,paths in assets.items():
        selected=[]
        for tree in (root/key,active/"sources"/key):
            if (tree/".git").exists() and tree.resolve() not in selected:
                selected.append(tree.resolve())
        for i,tree in enumerate(selected):
            candidates.append((f"storage-independent-assets-{key}-{i}",tree,paths))
    start=shutil.disk_usage(BASE).free
    with (out/".measurement-window.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        if (skipped/"results/launch.log").is_file():
            archive_superseded_build(skipped,receipt)
        for label,tree,allows in candidates:
            if shutil.disk_usage(BASE).free>=target:break
            path=receipt/(label+".json")
            if path.exists():continue
            prior=None
            if git(tree,"config","--bool","core.sparseCheckout",check=False).stdout.strip()==b"true":
                patterns=set(git(tree,"sparse-checkout","list").stdout.decode().splitlines())
                for earlier in BASE.glob("batch-*/results/checkout-space/*.json"):
                    if earlier.name.endswith(".planned.json"):continue
                    row=json.loads(earlier.read_text())
                    if row.get("tree")==str(tree) and patterns=={"/*",*["!/"+d+"/" for d in row.get("excluded",[])]}:
                        prior=earlier
                        break
            freed=compact(tree,allows,path,prior)
            if freed:print(label,freed,flush=True)
        summary=dict(time=datetime.datetime.now(datetime.timezone.utc).isoformat(),before=start,
             after=shutil.disk_usage(BASE).free,target=target,records=[p.name for p in receipt.glob("*.json") if p.name!="summary.json" and not p.name.endswith(".planned.json")])
        atomic(receipt/"summary.json",summary)
        with (receipt/"history.jsonl").open("a") as f:f.write(json.dumps(summary)+"\n")
if __name__=="__main__":main()
