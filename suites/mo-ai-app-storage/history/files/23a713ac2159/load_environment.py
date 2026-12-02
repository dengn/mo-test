"""Record the resource envelope and independent local activity to qualify performance samples."""
import datetime
import os
from pathlib import Path
from resources import memory_snapshot

def sample(folder):
    cgroup=Path("/sys/fs/cgroup")
    tags={}
    for process in Path("/proc").glob("[0-9]*"):
        try:
            comm=(process/"comm").read_text().strip()
            if comm in {"go","compile","link","ld","ld.lld","rustc","cc1","cc1plus","cargo","gzip","tar","uv"}:
                tags[comm]=tags.get(comm,0)+1
            if comm.startswith("python"):
                fields=(process/"cmdline").read_bytes().split(b"\0")
                if len(fields)>1:
                    script=Path(os.fsdecode(fields[1])).name
                    if script in {"component_trial.py","adapter_smoke.py","verified_batch.py"}:tags[script]=tags.get(script,0)+1
        except (OSError,UnicodeError):continue
    disk=os.statvfs(folder)
    return dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),disk_free_bytes=disk.f_bavail*disk.f_frsize,
        memory=memory_snapshot(),cpu_max=(cgroup/"cpu.max").read_text().strip(),
        cpu=dict(line.split() for line in (cgroup/"cpu.stat").read_text().splitlines()),other_processes=tags)
