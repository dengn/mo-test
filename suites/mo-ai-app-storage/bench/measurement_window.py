"""Coordinate timed measurements and independent single-project functional checks on one instance."""
import fcntl
import json
import os
from pathlib import Path
import time

class MeasurementWindow:
    def __init__(self, folder):
        self.folder=folder
        self.lock=(folder.parent/".measurement-window.lock").open("a")
        self.mark("waiting")
        fcntl.flock(self.lock,fcntl.LOCK_EX)
        self.mark("timed")

    def mark(self, stage):
        name=self.folder/"measurement-state.json"
        tmp=name.with_suffix(".part")
        tmp.write_text(json.dumps(dict(stage=stage,pid=os.getpid(),updated=time.time())))
        tmp.replace(name)

    def recovery(self):
        self.mark("recovery")
        self.lock.close()

    def done(self):
        self.mark("completed")

def active_case(out):
    root=out.parent
    for proc in Path("/proc").glob("[0-9]*"):
        try: args=(proc/"cmdline").read_bytes().split(b"\0")
        except (FileNotFoundError,PermissionError,ProcessLookupError):continue
        if len(args)<4 or args[1] not in [os.fsencode(root/"bench/app_sweep.py"),os.fsencode(root/"bench/capacity_sweep.py")]:continue
        folder=out/os.fsdecode(args[3]); stage=folder/"measurement-state.json"
        if stage.is_file():
            data=json.loads(stage.read_text())
            if data["pid"]==int(proc.name) and data["stage"]=="recovery":return folder
        elif (folder/"cold-worker.log").is_file() and not (folder/"readback.json").exists():
            return folder
    return None

