from pathlib import Path
import shutil

root = Path(__file__).resolve().parents[1]
dest = root / "npm-gruai"
for name in ("server/db.ts", "server/hooks/event-receiver.ts"):
    target=dest/name
    target.parent.mkdir(parents=True,exist_ok=True)
    shutil.copyfile(root/"sources/gruai"/name,target)
shutil.copyfile(root/"bench/gruai-case.ts",dest/"case.ts")
if not (dest/"node_modules").exists():
    (dest/"node_modules").symlink_to(root/"npm-enclave/node_modules",target_is_directory=True)
