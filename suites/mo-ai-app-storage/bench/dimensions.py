"""Audit tested concurrency, sustained reads/writes, retained volume and stopping conditions."""
import csv
import io
import json
from pathlib import Path

root=Path(__file__).resolve().parents[1]
out=root/"results"
tag=json.loads((out/"main-live-verified.json").read_text())["sha"][:8]
coverage=list(csv.DictReader((out/"100-project-coverage.csv").open()))
records=[]
for row in coverage:
    report=dict(project=row["project"],functional=bool(row["functional_proof"]),lifecycle_max_fully_verified_clients=None,lifecycle_attempted_clients=None,lifecycle_boundary=None,shared_profiles={},retained_levels=None,retained_writes_or_vectors=None,retained_boundary=None,evidence=[])
    if row["lifecycle_pressure"]:
        path=out/row["lifecycle_pressure"]
        levels=json.loads(path.with_name("levels.json").read_text())
        report.update(lifecycle_max_fully_verified_clients=max((s["clients"] for s in levels if s["clients"]==s["verified"]),default=0),lifecycle_attempted_clients=levels[-1]["clients"],lifecycle_boundary=json.loads(path.read_text())["boundary"])
        report["evidence"].append(row["lifecycle_pressure"])
    if row["pressure_readback"]:
        path=out/row["pressure_readback"];folder=path.parent
        source=next((folder/n for n in ("phases.json","pressure.json","levels.json") if (folder/n).is_file()),None)
        if source:
            stages=json.loads(source.read_text())
            for stage in stages if isinstance(stages,list) else []:
                width=stage.get("clients",stage.get("Clients"))
                if width is None: continue
                name=stage.get("profile",stage.get("Profile","vector-top-k"))
                summary=report["shared_profiles"].setdefault(name,{"largest_error_free_width":0,"last_width":None,"last_errors":None,"boundary":None})
                errors=stage.get("errors",stage.get("Errors"))
                ack=next((stage[k] for k in ("ack","acked","Success","verified_top10") if k in stage),0)
                if errors==0 and ack>0:summary["largest_error_free_width"]=max(width,summary["largest_error_free_width"])
                summary.update(last_width=width,last_errors=errors,boundary=stage.get("boundary"))
                if errors:summary["boundary"]="reported application or database error"
            report["evidence"].append(str(source.relative_to(out)))
        if row["project"].lower()=="hkuds/lightrag" and path.name=="cold.json":
            cold=json.loads(path.read_text())
            report.update(retained_levels=len(json.loads((folder/"levels.json").read_text())),retained_writes_or_vectors=cold["rows"],retained_boundary=cold["boundary"])
        if folder.name.startswith("sweep_"):
            cap_name="sweep_capacity_"+folder.name[len("sweep_"):].split("_"+tag)[0]+"_"+tag
            caps=[path] if folder.name.startswith("sweep_capacity_") else [out/(cap_name+s)/"readback.json" for s in ("","_r2","_r3")]
            from project_catalog import names
            project={names[key].lower():key for key in ("openclaw","chatui","gruai","orkas")}.get(row["project"].lower())
            revisions=out/((project or "")+"-field-compatibility")/"revisions.json"
            if project and revisions.is_file():
                change=json.loads(revisions.read_text())
                if change.get("shared_after")==str(path.relative_to(out)) and change.get("capacity_after"):
                    caps=[out/change["capacity_after"]]
            cap=next((candidate for candidate in caps if candidate.is_file() and json.loads(candidate.read_text()).get("verified_write_acks",0)>0),caps[0])
            if cap.exists() and json.loads(cap.read_text()).get("verified_write_acks",0)>0:
                c=json.loads(cap.read_text());report.update(retained_levels=c["levels"],retained_writes_or_vectors=c["verified_write_acks"],retained_boundary=c["boundary"])
                report["evidence"].append(str(cap.relative_to(out)))
        # A specialized earlier shared runner keeps its original directory name.
        special={"memtensor/memos":"memos","optuna/optuna":"optuna","hkuds/lightrag":"lightrag","songquanpeng/one-api":"oneapi","kubeflow/katib":"katib"}
        key=special.get(row["project"].lower())
        if key and not report.get("retained_levels"):
            for suffix in ("","_r2","_r3"):
                cap=out/("sweep_capacity_"+key+"_"+tag+suffix)/"readback.json"
                if not cap.exists():continue
                value=json.loads(cap.read_text())
                if value.get("verified_write_acks",0)>0:
                    report.update(retained_levels=value["levels"],retained_writes_or_vectors=value["verified_write_acks"],retained_boundary=value["boundary"])
                    report["evidence"].append(str(cap.relative_to(out)))
                    break
        report["evidence"].append(row["pressure_readback"])
    records.append(report)
def atomic(path,data):
    tmp=path.with_suffix(".tmp")
    tmp.write_text(data)
    tmp.replace(path)
atomic(out/"pressure-dimensions.json",json.dumps(records,ensure_ascii=False,indent=2))
summary=dict(functional=sum(x["functional"] for x in records),at_least_one_pressure_readback=sum(bool(x["evidence"]) for x in records),verified_multiclient_lifecycle=sum((x["lifecycle_max_fully_verified_clients"] or 0)>=2 for x in records),shared_database_sweep=sum(bool(x["shared_profiles"]) for x in records),dedicated_retained_volume_readback=sum(x["retained_levels"] is not None for x in records))
atomic(out/"pressure-dimensions-totals.json",json.dumps(summary,indent=2))
