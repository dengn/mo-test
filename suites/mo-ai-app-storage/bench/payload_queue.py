"""Add one size sweep, when a text-bearing application has completed both primary workloads."""
import csv
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
from component_trial import dump
from payload_fixture import FIELDS
from adaptive_queue import FOUNDATION, INTERPRETER
from project_catalog import names
from resources import resource_limit
import campaign as c

def boundary_for(last):
    if last.get("application_truncated"):return "application caps log messages at 4000 UTF-16 code units, matched SQLite"
    if last["cold_verified"]:return "64 MiB per-field harness ceiling"
    error=" ".join([last.get("error",""),last.get("native_server_error",{}).get("message",""),*(r["message"] for r in last.get("exception_chain",[]))]).lower()
    if last.get("project")=="hayhooks" and "input exceeds its configured byte limit" in error:return "application input byte limit (Hayhooks StoreConfig.max_payload_bytes)"
    if "packet bigger than" in error and "max_allowed_packet" in error:return "server max_allowed_packet limit"
    if "larger than dest length" in error or "data too long" in error or "too long for the column" in error:return "database column length limit"
    if last["write_ack"]:return "readback failure"
    return "write, initialization or harness boundary"

def verify_openclaw_migration():
    out=c.OUT
    tag=c.sha[:8]
    with (out/".dispatch-openclaw-field-migration.lock").open("a") as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        for attempt in range(1,4):
            case=f"sweep_openclaw_field_migration_{tag}_{attempt}"
            if (out/case/"verified.json").is_file():return True
            label="check-"+case
            if (out/(label+".log")).exists():continue
            return c.phase(label,c.py("venv","openclaw_field_regression.py",case),300)
    return False

def historical_payloads(root, adaptations):
    measured=set()
    for path in root.parent.glob("batch-*/results/payload_*/boundary.json"):
        if path.parents[2]==root:continue
        boundary=json.loads(path.read_text())
        key=boundary["project"]
        if not boundary.get("largest_cold_verified_bytes") or boundary["boundary"]=="16 MiB per-field harness ceiling":continue
        repo=names[FOUNDATION.get(key,key)].lower()
        wanted=adaptations[repo]
        levels=json.loads(path.with_name("levels.json").read_text())
        work=path.parents[1]/levels[-1]["folder"]/"workload.json"
        if work.is_file():
            recorded=json.loads(work.read_text())
            if recorded.get("tested_app_commit")==wanted["app_commit"] and recorded.get("adaptation_sha256")==wanted["sha256"]:
                measured.add(key)
                continue
        changes=path.parents[1]/(key+"-field-compatibility")/"revisions.json"
        if changes.is_file():
            revised=json.loads(changes.read_text())
            if revised.get("after_patch_sha256")==wanted["sha256"] and revised.get("payload_after")==str(path.relative_to(path.parents[1])):
                measured.add(key)
    return measured

def retest_source_patch(project,tag):
    revisions=c.OUT/(project+"-field-compatibility")/"revisions.json"
    record=json.loads(revisions.read_text())
    expected=record["after_patch_sha256"]
    payload=c.OUT/("payload_"+project+"_"+tag+"_r2")/"boundary.json"
    if payload.is_file() and not record.get("payload_after"):
        record["payload_after"]=str(payload.relative_to(c.OUT))
        dump(revisions,record)
    for mode,script in (("shared","app_sweep.py"),("capacity","capacity_sweep.py")):
        stem=("sweep_" if mode=="shared" else "sweep_capacity_")+project+"_"+tag
        for attempt in ("_r2","_r3"):
            stage=stem+attempt
            folder=c.OUT/stage
            proof=folder/"readback.json"; workload=folder/"workload.json"
            if proof.is_file() and workload.is_file() and json.loads(proof.read_text()).get("verified_write_acks",0)>0 and json.loads(workload.read_text()).get("adapter_patch_sha256")==expected:
                record[mode+"_after"]=f"{stage}/readback.json"
                dump(revisions,record)
                break
            label="adaptive-"+mode+"-"+stage
            if folder.exists() or (c.OUT/(label+".log")).exists():continue
            c.phase(label,c.py(project+"-venv",script,project,stage),2400)
            return True
        else:return False
    return False

def main():
    root,out=c.R,c.OUT
    successor=root.parent/"results/successor-batch.json"
    if successor.is_file():
        handoff=json.loads(successor.read_text())
        if handoff["previous"]==root.name and handoff.get("finish_capacity_stage") and not (root.parent/handoff["target"]/"results/native-build-failed.json").exists():
            return
    from maintain_spill_space import main as maintain
    maintain()
    c.sha=json.loads((out/"main-live-verified.json").read_text())["sha"]
    tag=c.sha[:8]
    with (root.parent/"results/verified-pressure-dimensions.csv").open() as src:
        paired=list(csv.DictReader(src))
    both={r["project"].lower() for r in paired if c.sha in r["shared_and_retained_same_build"].split()}
    complete={r["project"].lower() for r in paired if r.get("delivered_source_shared_and_capacity_commits")}
    functional=json.loads((out/"current-status.json").read_text())["functional_projects"]
    adaptations={r["project"].lower():r for r in json.loads((out/"100-project-adaptations.json").read_text())}
    # A rejected fixture can consume two attempts before diagnosis. Give its corrected inputs
    # a turn on this native build while the original stage journals are still available.
    from adaptive_queue import step as repair
    interrupted=[*out.glob("sweep_*/fixture-error.json"),*out.glob("sweep_*/runner-interruption.json")]
    for key in sorted({json.loads(p.with_name("workload.json").read_text())["project"] for p in interrupted}):
        if repair(only_project=key):return
    previous_gateway=root.parent/"batch-ec945a63/results/sweep_oneapi_ec945a63/phases.json"
    if ("one-api-0.6.10" in functional and "songquanpeng/one-api" not in complete and previous_gateway.is_file()
        and not (out/("sweep_oneapi_"+tag)).exists()):
        if any(row["profile"]=="write" and row["ack"]==0 and row["errors"] for row in json.loads(previous_gateway.read_text())):
            if repair(only_project="oneapi"):return
    previous=historical_payloads(root,adaptations)
    if "lmnr-ai/lmnr" in both:
        wanted=adaptations["lmnr-ai/lmnr"]["sha256"]
        measured=any(json.loads(p.with_name("workload.json").read_text()).get("adaptation_sha256")==wanted
                     for p in root.parent.glob("batch-*/results/sweep_lmnr_duplicate_prices_*/verified.json") if p.with_name("workload.json").is_file())
        if not measured:
            for attempt in (1,2):
                stage=f"sweep_lmnr_duplicate_prices_{tag}_{attempt}"
                if not (out/("contention-"+stage+".log")).exists():
                    c.phase("contention-"+stage,c.py("lmnr-venv","lmnr_duplicate_prices.py",stage),600)
                    return
    c.env.update(PYTHONPATH=str(root.parent/"matrixone-sqlalchemy"),OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",WANDB_MODE="offline",OTEL_SDK_DISABLED="true")
    missing_rejection_states=(json.loads(p.read_text()) for p in out.glob("sweep_size_*/payload.json") if not p.with_name("after-rejection.json").exists())
    if any(row.get("error") and not row["write_ack"] for row in missing_rejection_states):
        subprocess.run(c.py("venv","failed_payload_state.py"),cwd=root,check=True)
    packet_state=out/f"sweep_size_openclaw_{tag}_wide_67108864/after-rejection.json"
    if packet_state.exists() and json.loads(packet_state.read_text()).get("rejected_key_state")=="running":
        case=f"sweep_openclaw_packet_recovery_{tag}_1"
        if not (out/("check-"+case+".log")).exists():
            c.phase("check-"+case,c.py("venv","openclaw_packet_recovery.py",case),360)
    for project in ("documentai","claudemem"):
        for folder in out.glob("sweep_*"+project+"_"+tag+"*"):
            label="reconcile-counters-"+folder.name
            if (folder/"readback.json").is_file() and not (folder/"counter-reconciliation.json").exists() and not (out/(label+".log")).exists():
                c.phase(label,c.py("venv","counter_recovery.py",project,folder.name),120)
    chatui_case=f"sweep_chatui_field_recovery_{tag}_1"
    chatui_label="check-"+chatui_case
    if (out/"chatui-field-compatibility/rollback.patch").exists() and not (out/(chatui_label+".log")).exists():
        c.phase(chatui_label,c.py("chatui-venv","chatui_field_regression.py",chatui_case),360)
    for project in ("gruai","orkas"):
        if not (out/(project+"-field-compatibility")/"candidate.json").exists():continue
        for attempt in (1,2,3):
            case=f"sweep_{project}_field_migration_{tag}_{attempt}"
            if (out/case/"verified.json").exists():break
            label="check-"+case
            if not (out/(label+".log")).exists():
                c.phase(label,c.py(project+"-venv",project+"_field_regression.py",case),360)
                break
    if (out/f"payload_hayhooks_{tag}/boundary.json").is_file():
        for attempt in (1,2,3):
            case=f"sweep_hayhooks_payload_limits_{tag}_{attempt}"
            if (out/case/"verified.json").is_file():break
            if not (out/("check-"+case+".log")).is_file():
                c.phase("check-"+case,c.py("hayhooks-venv","hayhooks_payload_limits.py",case),360)
                break
    if any(out.glob("sweep_hayhooks_payload_limits_"+tag+"_*/verified.json")):
        for attempt in (1,2,3):
            case=f"sweep_hayhooks_deployment_payload_{tag}_{attempt}"
            if (out/case/"verified.json").is_file():break
            if not (out/("check-"+case+".log")).exists():
                c.phase("check-"+case,c.py("hayhooks-venv","hayhooks_deployment_payload.py",case),600)
                break
    if (out/"hayhooks-field-compatibility/candidate.json").exists():
        for attempt in (1,2,3):
            case=f"sweep_hayhooks_snapshot_migration_{tag}_{attempt}"
            if (out/case/"verified.json").exists():break
            if not (out/("check-"+case+".log")).exists():
                c.phase("check-"+case,c.py("hayhooks-venv","hayhooks_snapshot_migration.py",case),600)
                break
    limit_proof=out/f"sweep_capacity_hayhooks_{tag}/readback.json"
    if limit_proof.exists() and json.loads(limit_proof.read_text()).get("verified_write_acks")==999:
        for attempt in (1,2,3):
            case=f"sweep_hayhooks_admission_{tag}_{attempt}"
            if (out/case/"verified.json").exists():break
            if not (out/("check-"+case+".log")).exists():
                c.phase("check-"+case,c.py("hayhooks-venv","hayhooks_admission.py",case),360)
                break
    if "memoryforge" in functional:
        billed=out/("sweep_memoryforge_shared_billing_"+tag)
        covered=False
        for prior in root.parent.glob("batch-*/results/sweep_memoryforge_shared_billing_*/verified.json"):
            identity=json.loads(prior.with_name("workload.json").read_text())
            source=adaptations[names["memoryforge"].lower()]
            if (identity["tested_app_commit"],identity["adaptation_sha256"])==(source["app_commit"],source["sha256"]):
                covered=True
                break
        label="check-"+billed.name
        if not covered and not (out/(label+".log")).exists():
            c.phase(label,c.py("venv","memoryforge_scope_load.py",billed.name),600)
            return
    repo="pathwaycom/serviette"
    if "serviette" in functional and repo in complete:
        digest=adaptations[repo]["sha256"]
        covered=any(json.loads(proof.with_name("workload.json").read_text()).get("adaptation_sha256")==digest
                    for proof in root.parent.glob("batch-*/results/sweep_serviette_vector_recall_*/verified.json"))
        if not covered:
            for attempt in range(1,4):
                case=f"sweep_serviette_vector_recall_{tag}_{attempt}"
                label="check-"+case
                if (out/case).exists() or (out/(label+".log")).exists():continue
                c.env.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
                c.phase(label,c.py("venv","serviette_vector_recall.py",case),1200)
                return
    if "pezzolabs/pezzo" in complete and not any(root.parent.glob("batch-*/results/sweep_pezzo_reads_*/verified.json")):
        for attempt in (1,2,3):
            case=f"sweep_pezzo_reads_{tag}_{attempt}"
            label="check-"+case
            if (out/case).exists() or (out/(label+".log")).exists():continue
            c.phase(label,c.py("pezzo-venv","pezzo_read_batches.py",case),900)
            return
    from expand_previous_clients import step as expand_clients
    if expand_clients():return
    for project in FIELDS:
        if resource_limit(root):return
        name=FOUNDATION.get(project,project)
        repo=names[name].lower()
        if project in previous:continue
        confirmed_revision=False
        if name in functional and (out/f"payload_{project}_{tag}/boundary.json").is_file():
            for change_file in out.glob(project+"-*/source-change.json"):
                change=json.loads(change_file.read_text())
                if change.get("after_functional") and change["after_patch_sha256"]==adaptations[repo]["sha256"]:
                    confirmed_revision=True
                    break
        if repo not in both and not (name in functional and (repo in complete or confirmed_revision)):continue
        revised=(out/(project+"-field-compatibility")/"revisions.json").is_file()
        if revised and project=="openclaw" and not verify_openclaw_migration():continue
        prefix=f"payload_{project}_{tag}"
        variant=(("_rollback" if project=="chatui" else "_wide") if revised else "")
        group_suffix="_r2" if revised else ""
        if not revised:
            base_stage=f"sweep_size_{project}_{tag}_"
            target=adaptations[repo]
            for original in out.glob(base_stage+"[0-9]*/workload.json"):
                if not original.parent.name.removeprefix(base_stage).isdigit():
                    continue
                identity=json.loads(original.read_text())
                if (identity.get("tested_app_commit"),identity.get("adaptation_sha256"))!=(target["app_commit"],target["sha256"]):
                    digest=target["sha256"] or target["app_commit"]
                    variant=group_suffix="_src"+digest[:8]
                    break
        spill_recovery=(project=="futureagi" and any(out.glob("sweep_spill_payload_readback_"+tag+"_*/verified.json")))
        if spill_recovery:
            group_suffix=variant="_spill"
        aggregate=out/(prefix+group_suffix)
        aggregate.mkdir(exist_ok=True)
        if project=="labelstudio" and not (aggregate/"boundary.json").exists():
            for attempt in (1,2):
                stage=f"sweep_labelstudio_task_payload_{tag}_{attempt}"
                if not (out/("size-"+stage+".log")).exists():
                    c.phase("size-"+stage,c.py("labelstudio-venv","labelstudio_field_sweep.py",stage),1000)
                    return
        if (aggregate/"boundary.json").exists():
            prior=json.loads((aggregate/"boundary.json").read_text())
            extend=prior["boundary"]=="16 MiB per-field harness ceiling" and prior["largest_cold_verified_bytes"]==16777216
            if extend:
                if not (aggregate/"boundary-to-16mib.json").exists():dump(aggregate/"boundary-to-16mib.json",prior)
            else:
                if revised and prior["largest_cold_verified_bytes"]>=65536 and retest_source_patch(project,tag):return
                continue
        rows=[]
        for size in (64,1024,4096,16384,65536,262144,1048576,4194304,16777216,33554432,67108864):
            # Before 16 MiB the original readbacks include complete byte-for-byte evidence.
            size_variant="" if spill_recovery and size<16777216 else variant
            db=f"sweep_size_{project}_{tag}"+size_variant+f"_{size}"
            label="size-"+db
            proof=out/db/"payload.json"
            if not proof.exists() and not (out/(label+".log")).exists():
                cmd=c.py(INTERPRETER.get(project,project+"-venv"),"payload_probe.py",project,db,str(size))
                if project=="superduper":c.env["LD_LIBRARY_PATH"]=str(root.parent/"cache/superduper-mysql/root/usr/lib/x86_64-linux-gnu")
                c.phase(label,cmd,600 if project=="labelstudio" else 240)
            row=json.loads(proof.read_text()) if proof.exists() else dict(project=project,bytes=size,write_ack=False,cold_verified=False,error="setup error or harness timeout; see stage log")
            if proof.is_file():
                identity=json.loads(proof.with_name("workload.json").read_text())
                assert identity.get("tested_app_commit")==adaptations[repo]["app_commit"] and identity.get("adaptation_sha256")==adaptations[repo]["sha256"],db
            rows.append(dict(**row,folder=db,log=label+".log"))
            dump(aggregate/"levels.json",rows)
            if not row["cold_verified"] or row.get("application_truncated"):break
        last=rows[-1]
        reason=boundary_for(last)
        dump(aggregate/"boundary.json",dict(project=project,sized_field=FIELDS[project],build=c.sha,largest_cold_verified_bytes=max((r.get("retained_utf8_bytes",r["bytes"]) for r in rows if r["cold_verified"]),default=0),last_tested_bytes=last["bytes"],boundary=reason,levels=len(rows)))
        break

if __name__=="__main__":main()
