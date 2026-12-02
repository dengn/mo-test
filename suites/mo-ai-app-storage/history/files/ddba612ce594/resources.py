"""Cgroup RAM pressure excluding reclaimable clean file cache, including dirty pages and shared memory."""
import os
from pathlib import Path
CG=Path("/sys/fs/cgroup")
def memory_snapshot():
    stat=dict((parts[0],int(parts[1])) for line in (CG/"memory.stat").read_text().splitlines() if (parts:=line.split()))
    current=int((CG/"memory.current").read_text())
    cap=int((CG/"memory.max").read_text())
    reclaimable=max(0,stat["active_file"]+stat["inactive_file"]-stat.get("file_dirty",0)-stat.get("file_writeback",0)-stat.get("shmem",0))
    return {"current":current,"nonreclaimable_estimate":max(0,current-reclaimable),"limit":cap}
def working_set():
    return memory_snapshot()["nonreclaimable_estimate"]
def resource_limit(path):
    ram=memory_snapshot()
    if ram["nonreclaimable_estimate"]>min(14*2**30,ram["limit"]-2*2**30):
        return "RAM reserve of 2 GiB"
    v=os.statvfs(path)
    if v.f_bavail*v.f_frsize<2*2**30:return "2 GiB disk reserve"
    return None
