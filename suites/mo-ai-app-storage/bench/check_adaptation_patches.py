"""Apply each distributed patch to the tested upstream tree using a disposable Git index and object store."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile

from project_catalog import names

root=Path(__file__).resolve().parents[1]
out=root/"results"
trees={repo.lower():root/"sources"/key for key,repo in names.items() if (root/"sources"/key).is_dir()}
rows=json.loads((out/"100-project-adaptations.json").read_text())
module=json.loads((out/"mindshub-submodule.json").read_text())
records=[]
for row in rows:
    artifact=row["artifact"] or ""
    if not artifact.startswith("patches/"):
        continue
    tree=trees[row["project"].lower()].resolve()
    sha=row["app_commit"]
    if row["project"]==module["project"]:
        gitlink=subprocess.check_output(["git","-C",tree,"ls-tree",sha,module["apply_patch_in"]],text=True)
        assert gitlink.split()[2]==module["module_commit"]
        tree=tree/module["apply_patch_in"]
        sha=module["module_commit"]
    patch=next(p for p in [out/"app-patches"/Path(artifact).name,
        root.parent/"results/app-patches"/Path(artifact).name,
        root.parent/"results/memos-main-export/memos.patch"] if p.is_file() and hashlib.sha256(p.read_bytes()).hexdigest()==row["sha256"])
    rec=dict(project=row["project"],app_commit=row["app_commit"],patch_base=sha,
             patch_path=artifact,patch_sha256=row["sha256"])
    git=["git","-c","core.sparseCheckout=false","-c","index.sparse=false","-C",str(tree)]
    with (out/".measurement-window.lock").open("a") as gate, tempfile.TemporaryDirectory() as stage:
        fcntl.flock(gate,fcntl.LOCK_SH)
        tmp=Path(stage)
        objects=tmp/"objects"
        objects.mkdir()
        common=subprocess.check_output([*git,"rev-parse","--path-format=absolute","--git-common-dir"],text=True).strip()
        env=dict(os.environ,GIT_INDEX_FILE=str(tmp/"index"),GIT_OBJECT_DIRECTORY=str(objects),
                 GIT_ALTERNATE_OBJECT_DIRECTORIES=str(Path(common)/"objects"),GIT_NO_LAZY_FETCH="1")
        def run(*args):
            return subprocess.run([*git,*args],env=env,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout
        try:
            run("read-tree",sha)
            run("apply","--cached","--whitespace=nowarn",patch)
            paths=run("diff","--cached","--no-renames","--name-only","-z",sha).decode().split("\0")
            different=[]
            for name in filter(None,paths):
                match=run("ls-files","--stage","--",name).split()
                disk=tree/name
                if not match:
                    if disk.exists() or disk.is_symlink():different.append(name)
                    continue
                if disk.is_symlink():data=os.fsencode(os.readlink(disk))
                elif disk.is_file():data=disk.read_bytes()
                else:different.append(name);continue
                if data!=run("cat-file","blob",match[1].decode()):different.append(name)
            rec.update(applied=True,touched_paths=len([p for p in paths if p]),working_tree_content_differences=different)
            lock_checks=[]
            for item in row.get("dependency_lock_patches",[]):
                receipt=json.loads((root/item["receipt"]).read_text())
                companion=out/"dependency-lock-patches"/receipt["companion_patch"]
                check=dict(path=item["artifact"],patch_sha256=item["sha256"],manager=receipt["package_manager"])
                try:
                    assert hashlib.sha256(companion.read_bytes()).hexdigest()==item["sha256"]
                    local_path=receipt["lockfile"]
                    oid=run("ls-files","--stage","--",local_path).split()[1].decode()
                    try:original=run("cat-file","blob",oid)
                    except subprocess.CalledProcessError:
                        original=(tree/local_path).read_bytes()
                        write=subprocess.run([*git,"hash-object","-w","--stdin"],env=env,input=original,check=True,capture_output=True)
                        assert write.stdout.decode().strip()==oid
                    assert hashlib.sha256(original).hexdigest()==receipt["primary_lock_sha256"]
                    run("apply","--cached","--whitespace=nowarn",companion)
                    after=run("ls-files","--stage","--",local_path).split()[1].decode()
                    check["result_lock_sha256"]=hashlib.sha256(run("cat-file","blob",after)).hexdigest()
                    assert check["result_lock_sha256"]==receipt["result_lock_sha256"]
                    check["applied_on_primary"]=True
                except (AssertionError,OSError,subprocess.CalledProcessError) as exc:
                    check.update(applied_on_primary=False,error=repr(exc))
                lock_checks.append(check)
            if lock_checks:rec["dependency_lock_replay"]=lock_checks
        except subprocess.CalledProcessError as exc:
            rec.update(applied=False,error=exc.stderr.decode(errors="replace")[:1600])
    records.append(rec)
dest=out/"tested-patch-application.json"
tmp=dest.with_suffix(".part")
tmp.write_text(json.dumps(records,ensure_ascii=False,indent=2))
tmp.replace(dest)
print(json.dumps(dict(patches=len(records),applied=sum(r["applied"] for r in records),
  matched_source=sum(r.get("working_tree_content_differences")==[] for r in records),
  lock_patches=sum(len(r.get("dependency_lock_replay",[])) for r in records),
  locks_on_primary=sum(x["applied_on_primary"] for r in records for x in r.get("dependency_lock_replay",[])))))
