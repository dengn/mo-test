"""Combine only native-attested application evidence across batches, deduplicated by GitHub repository."""
import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

base=Path(__file__).resolve().parents[1]
out=base/"results"
catalog=list(csv.DictReader((out/"github-app-candidates.csv").open()))
history={r["project"].lower():{"project":r["project"],"functional":[],"pressure":[]} for r in catalog}
batches=[]
dimensions={key:{"capacity":[],"shared":[],"both":[],"complete":[],"per_key_capacity":[]} for key in history}
for evidence in sorted(base.glob("batch-*/results/100-project-coverage.csv")):
    att=evidence.parent/"main-live-verified.json"
    if not att.is_file():
        continue
    sha=json.loads(att.read_text())["sha"]
    if len(sha)!=40 or evidence.parent.parent.name!="batch-"+sha[:8]:
        continue
    batches.append(sha)
    with evidence.open() as table:
        rows_by_repo={r["project"].lower():r for r in csv.DictReader(table)}
    ledger_path=evidence.parent/"main-campaign.jsonl"
    succeeded=[Path(r["log"]) for r in (map(json.loads,ledger_path.read_text().splitlines()) if ledger_path.exists() else []) if r["main"]==sha and r["exit"]==0 and not r["guard"]]
    dimension_file=evidence.parent/"pressure-dimensions.json"
    if dimension_file.exists():
        for detail in json.loads(dimension_file.read_text()):
            key=detail["project"].lower()
            if key not in dimensions or not detail["functional"]:
                continue
            have_volume=(detail.get("retained_writes_or_vectors") or 0)>0 and bool(detail.get("retained_boundary"))
            per_key_capacity=False
            for entry in detail.get("evidence",[]):
                cap_path=evidence.parent/entry
                if not (cap_path.parent.name.startswith("sweep_capacity_") and cap_path.name=="readback.json" and cap_path.is_file()):continue
                cap_receipt=json.loads(cap_path.read_text())
                if cap_receipt.get("build")==sha and cap_receipt.get("verified_write_acks",0)>0 and cap_receipt.get("boundary"):
                    per_key_capacity=True
                    break
            if per_key_capacity:dimensions[key]["per_key_capacity"].append(sha)
            profiles=detail.get("shared_profiles",{})
            have_shared=bool(profiles) and any(p.get("largest_error_free_width",0)>=2 for p in profiles.values())
            row=rows_by_repo[key]
            shared_path=evidence.parent/row["pressure_readback"] if row["pressure_readback"] else None
            if per_key_capacity and have_shared and shared_path and shared_path.name=="readback.json" and row["functional_proof"] and (evidence.parent.parent/row["functional_proof"]).is_file():
                receipt=json.loads(shared_path.read_text())
                phases=shared_path.parent/"phases.json"
                if receipt.get("verified_write_acks",0)>0 and phases.is_file():
                    stages=json.loads(phases.read_text())
                    attested=receipt.get("build")==sha
                    if not receipt.get("build") and stages:
                        keyname=shared_path.parent.name.removeprefix("sweep_").split("_"+sha[:8])[0]
                        for logged in succeeded:
                            if keyname not in logged.stem or not logged.is_file() or "capacity" in logged.stem:
                                continue
                            logged_stages=[]
                            for line in logged.read_text(errors="replace").splitlines():
                                if not line.startswith("{"):continue
                                try:entry=json.loads(line)
                                except ValueError:continue
                                if isinstance(entry,dict) and "profile" in entry and "clients" in entry:
                                    logged_stages.append(entry)
                            if logged_stages==stages:
                                attested=True
                                break
                    terminal={s.get("profile") for s in stages if s.get("boundary")}
                    success={s.get("profile") for s in stages if s.get("ack",0)>0}
                    if attested and {"read","write","mixed"} <= terminal & success:
                        dimensions[key]["complete"].append(sha)
            if have_volume:dimensions[key]["capacity"].append(sha)
            if have_shared:dimensions[key]["shared"].append(sha)
            if have_volume and have_shared:dimensions[key]["both"].append(sha)
    with evidence.open() as f:
        for row in csv.DictReader(f):
            repo=row["project"].lower()
            if repo not in history or not row["functional_proof"]:
                continue
            if not (evidence.parent.parent/row["functional_proof"]).is_file():
                continue
            history[repo]["functional"].append(sha)
            for field in ("pressure_readback","lifecycle_pressure"):
                if row[field] and (evidence.parent/row[field]).is_file():
                    history[repo]["pressure"].append(sha)
                    break
def replace(name, text):
    from tempfile import NamedTemporaryFile
    with NamedTemporaryFile(mode="w",dir=out,delete=False) as tmp:
        tmp.write(text)
    Path(tmp.name).replace(out/name)
stream=io.StringIO()
writer=csv.writer(stream)
writer.writerow(["project","matrixone_functional_commits","matrixone_pressure_readback_commits"])
for item in history.values():
    writer.writerow([item["project"]," ".join(item["functional"])," ".join(item["pressure"])])
replace("verified-project-history.csv",stream.getvalue())
from source_revision_coverage import index
revision=index(base,history)
replace("exact-source-pressure-pairs.json",json.dumps([v for values in revision.values() for v in values],indent=2))
result=io.StringIO()
table=csv.writer(result)
table.writerow(["project","shared_multiclient_commits","retained_capacity_commits","shared_and_retained_same_build","read_write_mixed_boundaries_and_retained_same_build","all_acknowledged_capacity_keys_reconciled_commits","delivered_source_shared_and_capacity_commits"])
for key,row in dimensions.items():
    table.writerow([history[key]["project"]," ".join(row["shared"])," ".join(row["capacity"])," ".join(row["both"])," ".join(row["complete"])," ".join(row["per_key_capacity"])," ".join(x["build"] for x in revision.get(key,[]))])
replace("verified-pressure-dimensions.csv",result.getvalue())
replace("verified-totals.json",json.dumps({"as_of":datetime.now(timezone.utc).isoformat(),"candidate_projects":len(history),
    "functional_projects":sum(bool(item["functional"]) for item in history.values()),
    "pressure_readback_projects":sum(bool(item["pressure"]) for item in history.values()),"dedicated_capacity_projects":sum(bool(r["capacity"]) for r in dimensions.values()),"shared_and_retained_same_build":sum(bool(r["both"]) for r in dimensions.values()),"all_acknowledged_capacity_keys_reconciled_projects":sum(bool(r["per_key_capacity"]) for r in dimensions.values()),"read_write_mixed_boundaries_and_retained_same_build":sum(bool(r["complete"]) for r in dimensions.values()),"delivered_source_with_read_write_mixed_and_reconciled_capacity":sum(bool(v) for v in revision.values()),"batch_commits":batches},indent=2))
