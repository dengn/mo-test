"""Bind the service binary and data directory to the upstream ref before launching."""
import hashlib
import json
import os
import shutil
import subprocess
from datetime import datetime, timezone
from pathlib import Path

root=Path(__file__).resolve().parents[1]
src=root/"sources/matrixone-main"
def git(*args):
    return subprocess.check_output(["git","-C",str(src),*args],text=True).strip()
binary=src/"mo-service"
sha=git("rev-parse","HEAD")
observation=root/"results/upstream-at-launch.json"
remote=json.loads(observation.read_text())["object"]["sha"] if observation.exists() else git("ls-remote","https://github.com/matrixorigin/matrixone.git","refs/heads/main").split()[0]
pin=json.loads((root/"results/batch-start.json").read_text())
assert sha==pin["commit"],"binary must correspond to the official main commit selected for this campaign"
assert not git("diff","HEAD","--name-only"),"tracked source changes"
version=subprocess.check_output([str(binary),"--version"],text=True,stderr=subprocess.STDOUT)
built=next(line.partition(": ")[2] for line in version.splitlines() if line.strip().startswith("Git commit ID: "))
assert len(built)>=7 and sha.startswith(built) and git("rev-parse",built)==sha,version
with binary.open("rb") as stream:
    digest=hashlib.file_digest(stream,"sha256").hexdigest()
run=root/("main-"+sha[:12])
run.mkdir()
(run/"etc").mkdir()
shutil.copytree(src/"etc/launch",run/"etc/launch")
# Bind the test SQL listener to loopback and use a port unique to this campaign.
cn=run/"etc/launch/cn.toml"
cn.write_text(cn.read_text()+'\n[cn.frontend]\nhost = "127.0.0.1"\nport = 16001\n')
attestation=dict(remote="https://github.com/matrixorigin/matrixone.git",ref="refs/heads/main",commit=sha,
                 checked_at=datetime.now(timezone.utc).isoformat(),selected_at=pin["checked_at"],remote_at_launch=remote,binary=str(binary),binary_sha256=digest,
                 build_info=version,service_pid=os.getpid(),data_directory=str(run),port=16001)
(root/"results/main-version.json").write_text(json.dumps(attestation,indent=2))
os.chdir(run)
os.environ["GOMAXPROCS"]="4"
with (run/"server.log").open("xb",buffering=0) as log:
    os.dup2(log.fileno(),1)
    os.dup2(log.fileno(),2)
    os.execv(binary,[str(binary),"-launch","etc/launch/launch.toml"])
