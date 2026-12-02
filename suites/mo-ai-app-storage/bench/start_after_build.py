import os,subprocess,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
binary=root/"sources/matrixone-main/mo-service"
for _ in range(1800):
    if binary.is_file() and os.access(binary,os.X_OK):break
    time.sleep(1)
else:raise RuntimeError("Build did not produce a service binary")
expected=(root/"results/requested-main.txt").read_text().split()[0]
upstream=subprocess.check_output(["git","ls-remote","https://github.com/matrixorigin/matrixone.git","refs/heads/main"],text=True).split()[0]
(root/"results/ref-at-rollover.txt").write_text(upstream+"\n")
version=subprocess.check_output([str(binary),"--version"],stderr=subprocess.STDOUT,text=True)
assert "Git commit ID: "+expected[:8] in version
previous=root.parent/"batch-6674873f"
subprocess.run([str(root/"venv/bin/python"),str(root/"bench/retire_previous.py"),str(previous)],check=True)
os.execv(str(root/"venv/bin/python"),[str(root/"venv/bin/python"),str(root/"bench/launch_main.py")])
