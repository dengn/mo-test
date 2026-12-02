"""Bind the local listener's running ELF and launch configuration to the native build and official Git ref."""
from datetime import datetime,timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import subprocess

root=Path(__file__).resolve().parents[1]
out=root/"results"
def digest(path):
    with path.open("rb") as source:return hashlib.file_digest(source,"sha256").hexdigest()
def main():
    meta=json.loads((out/"main-version.json").read_text())
    live=json.loads((out/"main-live-verified.json").read_text())
    pin=json.loads((out/"batch-start.json").read_text())
    source=root/"sources/matrixone-main"
    git=subprocess.check_output(["git","-C",source,"rev-parse","HEAD"],text=True).strip()
    assert git==pin["commit"]==live["sha"]==meta["commit"]
    binary=Path(meta["binary"])
    proc=Path("/proc")/str(meta["service_pid"])
    assert digest(binary)==live["binary_sha256"]==meta["binary_sha256"]
    cmd=os.fsdecode((proc/"cmdline").read_bytes()).rstrip("\0").split("\0")
    assert Path(cmd[0]).resolve()==binary.resolve() and cmd[1:]==["-launch","etc/launch/launch.toml"]
    try:
        assert (proc/"exe").samefile(binary) and digest(proc/"exe")==meta["binary_sha256"]
        executable_evidence="running ELF inode and SHA256"
    except PermissionError:
        executable_evidence="launcher's pre-exec PID and SHA256, proc command line, on-disk ELF SHA256, live SQL attestation"
    observed=out/"upstream-at-launch.json"
    ref=json.loads(observed.read_text()) if observed.is_file() else None
    cfg={}
    for p in sorted((Path(meta["data_directory"])/"etc/launch").glob("*.toml")):cfg[p.name]=dict(sha256=digest(p),content=p.read_text())
    listening={}
    try:fds=list((proc/"fd").iterdir())
    except PermissionError:fds=[]
    for fd in fds:
        try:t=os.readlink(fd)
        except OSError:continue
        if t.startswith("socket:["):listening[t[8:-1]]=True
    front=[]
    socket_source="/proc/PID/fd with socket inode" if listening else "SQL listener on unique test port in the local network namespace"
    for p in (Path("/proc/net/tcp"),Path("/proc/net/tcp6")):
        if not p.is_file():continue
        for line in p.read_text().splitlines()[1:]:
            fields=line.split()
            if fields[3]!="0A" or (listening and fields[9] not in listening):continue
            addr,port=fields[1].split(":")
            if int(port,16)==meta["port"]:front.append(dict(table=p.name,address_hex=addr,port=meta["port"]))
    assert front and all(x["address_hex"] in ("0100007F","00000000000000000000000001000000") for x in front),front
    go=Path("/workspace/matrixone-env/tools/go/bin/go")
    cmd=os.fsdecode((proc/"cmdline").read_bytes()).rstrip("\0").split("\0")
    build_commands=[line for line in (out/"build.log").read_text(errors="replace").splitlines() if "go build " in line and "mo-service" in line]
    assert build_commands
    libraries={}
    for line in subprocess.check_output(["ldd",binary],text=True).splitlines():
        if "=>" not in line:continue
        soname,target=line.split("=>",1)
        loaded=Path(target.strip().split(" ")[0])
        if loaded.is_absolute() and loaded.resolve().is_relative_to(source.resolve()):
            libraries[soname.strip()]=dict(path=str(loaded.resolve().relative_to(source.resolve())),sha256=digest(loaded),bytes=loaded.stat().st_size)
    result=dict(server_reported_git_commit=live.get("server_git_commit"),server_reported_build_timestamp=live.get("server_build_timestamp"),server_reported_build_epoch=live.get("server_build_epoch"),built_shared_libraries=libraries,at=datetime.now(timezone.utc).isoformat(),sha=git,selected_upstream=pin,upstream_at_launch=ref,
            binary_sha256=live["binary_sha256"],binary_bytes=binary.stat().st_size,service_pid=meta["service_pid"],process_command=cmd,executable_evidence=executable_evidence,sql_listener=front,socket_evidence=socket_source,
            go_modules=subprocess.check_output([go,"version","-m",binary],text=True).splitlines(),
            elf_notes=subprocess.check_output(["readelf","-n",binary],text=True).splitlines(),go_build_commands_from_log=build_commands,
            launch_configuration=cfg,linux_release=platform.release(),architecture=platform.machine(),
            cpu_max=Path("/sys/fs/cgroup/cpu.max").read_text().strip(),memory_max_bytes=int(Path("/sys/fs/cgroup/memory.max").read_text()))
    tmp=out/"engine-build-provenance.part"
    tmp.write_text(json.dumps(result,indent=2))
    tmp.replace(out/"engine-build-provenance.json")
if __name__=="__main__":main()
