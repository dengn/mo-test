"""Cross-check every returned product in Streamer Sales' own application log against the write journal."""
import hashlib
import json
from pathlib import Path
import re
import time

root=Path(__file__).resolve().parents[1]
out=root/"results"
live=json.loads((out/"main-live-verified.json").read_text())
stage="sweep_capacity_streamer_"+live["sha"][:8]
folder=out/stage
log=out/("adaptive-capacity-"+stage+".log")
expected=set()
with (folder/"writes.jsonl").open() as source:
    for line in source:
        action,key,*rest=json.loads(line)
        if action=="ack":
            assert key not in expected
            expected.add(key)
assert json.loads((folder/"levels.json").read_text())[-1]["acknowledged"]==len(expected)
seen=set()
digest=hashlib.sha256()
progress=folder/"observed-return-progress.json"
def update(path,value):
    temp=path.with_suffix(".part")
    temp.write_text(json.dumps(value,ensure_ascii=False,indent=2))
    temp.replace(path)

with log.open("rb") as raw:
    while True:
        offset=raw.tell()
        line=raw.readline()
        if not line or not line.endswith(b"\n"):
            if not line and (folder/"readback.json").exists():break
            raw.seek(offset)
            time.sleep(.4)
            continue
        if b"get_db_product_info:" not in line or b" - [ProductInfo(" not in line:
            continue
        entry=line.decode()
        key=int(re.search(r"heighlights='item(-?\d+)'",entry)[1])
        assert key in expected or key==-1
        assert key not in seen and f"product_id={key+2}," in entry
        assert f"product_name='样本 {key} 🪶'" in entry
        assert "amount=9," in entry and "selling_price=12.5," in entry
        seen.add(key)
        digest.update(line)
        if len(seen)%2048==0:
            update(progress,dict(observed_acknowledged_keys=len(seen)-int(-1 in seen),expected=len(expected)))
assert seen==expected|{-1} and json.loads((folder/"readback.json").read_text())["verified_write_acks"]==len(expected)
update(progress,dict(observed_acknowledged_keys=len(expected),expected=len(expected)))
update(folder/"logged-return-audit.json",dict(build=live["sha"],native_binary_sha256=live["binary_sha256"],
    acknowledged_products=len(expected),distinct_returned_products=len(seen),baseline_products=1,
    fields=["heighlights","product_id","product_name","amount","selling_price"],
    sha256_of_application_return_lines=digest.hexdigest(),application_log=log.name))
print(len(expected),"distinct acknowledged products reconciled in application return log",flush=True)
