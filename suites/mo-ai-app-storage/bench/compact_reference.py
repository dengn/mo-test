"""Losslessly archive completed, stopped reference Postgres clusters; preserve all receipts."""
import datetime
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
base=Path(__file__).resolve().parents[2]
receipts=sorted([*base.glob("batch-*/results/case_*/verified.json"),*base.glob("batch-*/results/sweep_*/verified.json")])
for proof in receipts:
    pg=proof.parent/"pg-ref"
    if not pg.is_dir() or (pg/"postmaster.pid").exists() or any(pg.rglob("postmaster.pid")):continue
    if not (pg/"PG_VERSION").is_file() or (pg/"postmaster.pid").is_file():continue
    tar=proof.parent/"reference-postgres.tar.gz"
    if tar.exists():continue
    temp=tar.with_suffix(".partial")
    subprocess.run(["tar","-czf",temp,"-C",proof.parent,pg.name],check=True)
    # GNU tar compares content, type, link targets, permissions and size with the original.
    subprocess.run(["tar","-dzf",temp,"-C",proof.parent],check=True)
    if any(pg.rglob("postmaster.pid")):raise RuntimeError("reference cluster reopened")
    temp.replace(tar)
    with tar.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    (proof.parent/"reference-cluster-archive.json").write_text(json.dumps(dict(path=tar.name,sha256=digest,restore_command="tar -xzf "+tar.name,checked_at=datetime.datetime.now(datetime.timezone.utc).isoformat()),indent=2))
    shutil.rmtree(pg)
    print(proof.parent.name,tar.stat().st_size,flush=True)
