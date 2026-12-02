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
    free_bytes=disk.f_bavail*disk.f_frsize
    # The test service uses the same filesystem for LOCAL and the results directory.
    # This is the default ceiling computed from free bytes, before live reservations.
    spill_estimate=max(1,min(1<<40,free_bytes-max(16<<30,free_bytes//4)))
    return dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),disk_free_bytes=free_bytes,
        default_spill_ceiling_estimate_bytes=spill_estimate,
        memory=memory_snapshot(),cpu_max=(cgroup/"cpu.max").read_text().strip(),
        cpu=dict(line.split() for line in (cgroup/"cpu.stat").read_text().splitlines()),other_processes=tags)
