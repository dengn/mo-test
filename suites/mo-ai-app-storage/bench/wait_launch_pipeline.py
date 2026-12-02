import os,time
from pathlib import Path
root=Path(__file__).resolve().parents[1]
for _ in range(2400):
    if (root/"results/main-version.json").is_file():break
    time.sleep(1)
else:raise RuntimeError("No verified launch")
os.execv(str(root/"venv/bin/python"),[str(root/"venv/bin/python"),str(root/"bench/batch_pipeline.py")])
