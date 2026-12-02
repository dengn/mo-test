"""Record the resource envelope and independent local activity to qualify performance samples."""
import datetime
import json
import os
from pathlib import Path
from resources import memory_snapshot

def server_counters(folder):
    meta=json.loads((folder.parent/"main-version.json").read_text())
    proc=Path("/proc")/str(meta["service_pid"])
    try:
        stat=(proc/"stat").read_text().split(") ",1)
        if not stat[0].endswith(" (mo-service"):
            return None
        values=stat[1].split()
        status=dict(line.split(":",1) for line in (proc/"status").read_text().splitlines() if ":" in line)
    except (OSError,ValueError,IndexError):
        return None
    ticks=os.sysconf("SC_CLK_TCK")
    return dict(pid=meta["service_pid"],start_ticks=int(values[19]),ticks_per_second=ticks,
                user_ticks=int(values[11]),system_ticks=int(values[12]),
                minor_faults=int(values[7]),major_faults=int(values[9]),
                rss_bytes=int(status["VmRSS"].split()[0])*1024,
                anonymous_rss_bytes=int(status["RssAnon"].split()[0])*1024,
                lifetime_peak_rss_bytes=int(status["VmHWM"].split()[0])*1024,
                threads=int(status["Threads"]))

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
    io_by_device={}
    for line in (cgroup/"io.stat").read_text().splitlines():
        device,*counters=line.split()
        io_by_device[device]={key:int(value) for key,value in (c.split("=") for c in counters)}
    return dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(),disk_free_bytes=free_bytes,
        default_spill_ceiling_estimate_bytes=spill_estimate,
        server=server_counters(folder),cgroup_io_by_device=io_by_device,
        cgroup_memory_events={key:int(value) for key,value in
                              (line.split() for line in (cgroup/"memory.events").read_text().splitlines())},
        memory=memory_snapshot(),cpu_max=(cgroup/"cpu.max").read_text().strip(),
        cpu=dict(line.split() for line in (cgroup/"cpu.stat").read_text().splitlines()),other_processes=tags)
