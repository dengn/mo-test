"""Archive a retired campaign database without changing the live service or losing its files."""
import datetime,hashlib,json,os,shutil,subprocess,sys
from pathlib import Path
base=Path(__file__).resolve().parents[2]
for tag in sys.argv[1:]:
    assert len(tag)==8 and all(c in "0123456789abcdef" for c in tag)
    original_meta=base/"results/main-version.json"
    original=json.loads(original_meta.read_text()) if original_meta.is_file() else {}
    legacy=original.get("commit","").startswith(tag)
    batch=base if legacy else base/("batch-"+tag)
    if (base/"current-batch").resolve()==batch:raise RuntimeError("live batch")
    evidence=batch/"results"
    summary=json.loads((evidence/"main-version.json").read_text())
    recorded=(evidence/"continuing-on-new-main.json").exists() or any(("stopped previous binary "+summary["commit"]) in log.read_text(errors="replace") for log in base.glob("batch-*/results/launch.log"))
    if legacy:
        shut=evidence/"main-live-before-shutdown.json"
        proof=json.loads(shut.read_text()) if shut.exists() else {}
        live=json.loads((base/"current-batch/results/main-live-verified.json").read_text())
        recorded=proof.get("sha")==summary["commit"] and live["sha"]!=proof["sha"] and live["port"]==summary["port"]
    if not recorded:raise RuntimeError("retirement not documented")
    assert summary["commit"].startswith(tag)
    run=Path(summary["data_directory"])
    assert run.parent==batch and run.name=="main-"+summary["commit"][:12]
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if (proc/"cmdline").read_bytes().split(b"\0")[0]==os.fsencode(summary["binary"]):raise RuntimeError("source service active")
        except (FileNotFoundError,PermissionError,ProcessLookupError):pass
    source=run/"mo-data";archive=run/"mo-data.tar.gz"
    if not source.is_dir() or archive.exists():continue
    for proc in Path("/proc").glob("[0-9]*"):
        try:handles=list((proc/"fd").iterdir())+[proc/"cwd"]
        except (FileNotFoundError,PermissionError,ProcessLookupError):continue
        for handle in handles:
            try:dest=Path(os.readlink(handle))
            except (FileNotFoundError,PermissionError,ProcessLookupError,OSError):continue
            if dest.is_absolute() and (dest==source or source in dest.parents):raise RuntimeError("former database remains open")
    part=archive.with_suffix(".partial")
    subprocess.run(["tar","--sparse","-czf",part,"-C",run,source.name],check=True)
    subprocess.run(["tar","-dzf",part,"-C",run],check=True)
    with part.open("rb") as f:digest=hashlib.file_digest(f,"sha256").hexdigest()
    part.replace(archive)
    (evidence/"retired-database-archive.json").write_text(json.dumps(dict(commit=summary["commit"],archive=str(archive),sha256=digest,restore_from=str(run),restore_command="tar -xzf mo-data.tar.gz",compared_to_original=True,time=datetime.datetime.now(datetime.timezone.utc).isoformat()),indent=2))
    shutil.rmtree(source)
    print(summary["commit"],archive.stat().st_size,digest,flush=True)
