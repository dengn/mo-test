"""Keep a restorable archive of source-backed bytecode from already tested application environments."""
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import sys
import time
import zipfile

BASE = Path(__file__).resolve().parents[1]
FIRST_BUILD = datetime(2026, 12, 1, 6, 36, tzinfo=timezone.utc).timestamp()
ARCHIVES = BASE / "cache/completed-app-bytecode"


def candidate(file):
    if file.is_symlink() or file.parent.name != "__pycache__":
        return
    info = file.stat()
    if info.st_nlink != 1 or info.st_uid != os.getuid() or info.st_mtime < FIRST_BUILD:
        return
    try:
        source = Path(importlib.util.source_from_cache(str(file)))
    except ValueError:
        return
    if not source.is_file() or source.is_symlink():
        return
    with file.open("rb") as f:
        header = f.read(16)
    if len(header) != 16:
        return
    flags, = struct.unpack("<I", header[4:8])
    if flags == 0:
        stamp, size = struct.unpack("<II", header[8:])
        s = source.stat()
        if (stamp,size) != (int(s.st_mtime)&0xffffffff, s.st_size&0xffffffff):
            return
    elif flags in (1, 3):
        if header[:4] != importlib.util.MAGIC_NUMBER or importlib.util.source_hash(source.read_bytes()) != header[8:]:
            return
    else:
        return
    return info


def archive_env(env, receipt):
    token = str(env.relative_to(BASE)).replace("/", "_")
    target = ARCHIVES / (token + ".zip")
    if target.exists():
        return
    files = {}
    for file in env.rglob("__pycache__/*.pyc"):
        info = candidate(file)
        if info:
            files[file.relative_to(env).as_posix()] = info
    if sum(s.st_blocks*512 for s in files.values()) < 4<<20:
        return
    before = shutil.disk_usage(BASE).free
    tmp = target.with_suffix(".part")
    hashes = {}
    with zipfile.ZipFile(tmp, "x", compression=zipfile.ZIP_DEFLATED, compresslevel=4) as archive:
        for name in sorted(files):
            data = (env / name).read_bytes()
            hashes[name] = hashlib.sha256(data).hexdigest()
            archive.writestr(name, data)
        manifest = {name:dict(sha256=digest,mode=stat.S_IMODE(files[name].st_mode),
                               mtime_ns=files[name].st_mtime_ns) for name,digest in hashes.items()}
        archive.writestr("restore-manifest.json",json.dumps(manifest,separators=(",",":")))
    with zipfile.ZipFile(tmp) as archive:
        for name, digest in hashes.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != digest:
                raise IOError(name)
    tmp.replace(target)
    pruned = 0
    for name, original in files.items():
        file = env / name
        info = candidate(file)
        if info and (info.st_ino, info.st_mtime_ns, info.st_size) == (original.st_ino, original.st_mtime_ns, original.st_size):
            if hashlib.sha256(file.read_bytes()).hexdigest() == hashes[name]:
                file.unlink()
                pruned += 1
    with target.open("rb") as data:
        digest = hashlib.file_digest(data,"sha256").hexdigest()
    record = dict(environment=str(env), archive=str(target), archive_sha256=digest, archived=len(files),
                  released_caches=pruned, archived_bytes=target.stat().st_size, disk_free_before=before,
                  disk_free_after=shutil.disk_usage(BASE).free, restore_command=[sys.executable,str(Path(__file__).resolve()),"restore",str(target)],
                  basis="single-link campaign-generated Python caches with validated source header and verified ZIP contents")
    receipt.write(json.dumps(record)+"\n")
    receipt.flush()
    print(token,pruned,record["disk_free_after"],flush=True)


def restore(target):
    records=(json.loads(line) for receipt in BASE.glob("batch-*/results/archived-completed-bytecode.jsonl")
             for line in receipt.read_text().splitlines())
    rec=next(row for row in records if row["archive"]==str(target))
    with target.open("rb") as src:
        assert hashlib.file_digest(src,"sha256").hexdigest()==rec["archive_sha256"]
    env=Path(rec["environment"])
    with zipfile.ZipFile(target) as z:
        for name,saved in json.loads(z.read("restore-manifest.json")).items():
            path=env/name
            assert path.resolve().is_relative_to(env) and path.parent.name=="__pycache__"
            if path.exists():
                continue
            content=z.read(name)
            assert hashlib.sha256(content).hexdigest()==saved["sha256"]
            path.parent.mkdir(exist_ok=True)
            with path.open("xb") as f:
                f.write(content)
            os.chmod(path,saved["mode"])
            os.utime(path,ns=(saved["mtime_ns"],saved["mtime_ns"]))


def main():
    root=(BASE/"current-batch").resolve()
    sys.path.insert(0,str(root/"bench"))
    from project_catalog import FOUNDATION, names
    from measurement_window import active_case
    out=root/"results"
    complete={r["project"].lower() for r in json.loads((BASE/"results/exact-source-pressure-pairs.json").read_text())}
    candidates=set()
    busy=set()
    for key,repo in {**names,**{k:names[v] for k,v in FOUNDATION.items()}}.items():
        env=root/(key+"-venv")
        if env.is_dir():
            (candidates if repo.lower() in complete else busy).add(env.resolve())
    candidates.difference_update(busy)
    ARCHIVES.mkdir(exist_ok=True)
    with (out/".completed-bytecode.lock").open("a") as owner, (out/"archived-completed-bytecode.jsonl").open("a") as receipt:
        fcntl.flock(owner,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for env in sorted(candidates,key=lambda p:(p.name not in {"toolkit-venv","qlib-venv","cognee-venv","langflow-venv","labelstudio-venv"},p.name)):
            if shutil.disk_usage(BASE).free>=int(16.8*(1<<30)) or (BASE/"current-batch").resolve()!=root:
                break
            with (out/".measurement-window.lock").open("a") as window:
                while True:
                    fcntl.flock(window,fcntl.LOCK_EX)
                    if active_case(out):
                        break
                    fcntl.flock(window,fcntl.LOCK_UN)
                    time.sleep(2)
                archive_env(env,receipt)
            time.sleep(.3)


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="restore":
        restore(Path(sys.argv[2]).resolve())
    else:
        main()
