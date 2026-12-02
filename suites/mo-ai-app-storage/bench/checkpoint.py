"""Snapshot verified case evidence without database files, artifacts or server logs."""
import csv,fcntl,hashlib,json,zipfile,subprocess,os,sys
from datetime import datetime,timezone
from pathlib import Path
root=Path(__file__).resolve().parents[1]
out=root/"results"
snapshot_lock=(out/".checkpoint.lock").open("a")
fcntl.flock(snapshot_lock,fcntl.LOCK_EX)
base=root.parent
att=json.loads((out/"main-live-verified.json").read_text())
sha=att["sha"]
ledger=[json.loads(line) for line in (out/"main-campaign.jsonl").read_text().splitlines()]
labels={"MemOS-cold":("memos","MOS chat plus persisted user, cube and association"),"Optuna":("optuna","trials, suggestions and intermediate values"),"Optuna-Dashboard":("optuna-dashboard","dashboard HTTP study and notes"),"MLflow-3.7":("mlflow-3.7","tracking client and metric histories"),"OpenAI-Agents":("openai-agents-python","SQLAlchemySession operations"),"Google-ADK":("adk-python","sessions, state and events"),"ChatterBot":("chatterbot","training and best-match responses"),"Qlib":("qlib","model training and experiment records"),"Agno":("agno","agent turns with persisted sessions"),"LightRAG":("lightrag","native vector storage integration"),"One-API":("one-api-0.6.10","HTTP model gateway and persisted credentials")}
labels["MLflow-3.7-r2"]=labels["MLflow-3.7"]
newdirs={"labelstudio":"label-studio","toolkit":"agent-service-toolkit","llama":"llama-index","graph":"langgraph","basic":"basic-memory","aichat":"ai-chatbot"}
def rev(repo):
    return subprocess.check_output(["git","-C",str(root/"sources"/repo),"rev-parse","HEAD"],text=True).strip()
cases={}
for row in ledger:
    if row["label"] in labels and row["exit"]==0 and row["main"]==sha and row["guard"] is None:
        repo,scope=labels[row["label"]]
        cases[repo]={"scope":scope,"commit":rev(repo),"proof":str(Path(row["log"]).relative_to(root))}
for proof in sorted(out.glob("case_*/verified.json"),key=lambda p:p.stat().st_mtime_ns):
    value=json.loads(proof.read_text())
    if value["build"]!=sha:continue
    repo=newdirs.get(value["project"],value["project"])
    cases[repo]={"scope":value["scope"],"commit":rev(repo),"proof":str(proof.relative_to(root))}
    if "adaptation_sha256" in value:cases[repo]["adaptation_sha256"]=value["adaptation_sha256"]
for proof in sorted(out.glob("native_*/verified.json")):
    v=json.loads(proof.read_text())
    if v["build"]==sha:
        cases[v["project"]]={"scope":v["scope"],"commit":rev(v["project"]),"proof":str(proof.relative_to(root))}
summary={"matrixone":att,"checked_at":json.loads((out/"main-version.json").read_text())["checked_at"],"candidates":len(list(csv.DictReader((base/"results/github-app-candidates.csv").open()))),"functional_project_count":len(cases),"functional_projects":cases,"stages":ledger}
def save_status():
    temp=out/"current-status.part"
    temp.write_text(json.dumps(summary,indent=2,ensure_ascii=False))
    temp.replace(out/"current-status.json")
save_status()
subprocess.run(["python3",str(root/"bench/coverage.py")],check=True)
subprocess.run(["python3",str(root/"bench/dimensions.py")],check=True)
if (base/"results/project-load-results.csv").is_file() and (root/"results/tested-source-licenses.json").is_file():
    subprocess.run(["python3",str(root/"bench/adaptation_index.py")],check=True)
subprocess.run(["python3",str(base/"bench/verified_history.py")],check=True)
subprocess.run(["python3",str(base/"bench/project_load_report.py")],check=True)
subprocess.run(["python3",str(base/"bench/report_boundaries.py")],check=True)
subprocess.run(["python3",str(base/"bench/report_resource_samples.py")],check=True)
summary["progress_as_of"]=datetime.now(timezone.utc).isoformat()
summary["current_build_pressure"]=json.loads((out/"pressure-dimensions-totals.json").read_text())
with (base/"results/verified-pressure-dimensions.csv").open() as pressure:
    summary["current_build_pressure"]["read_write_mixed_boundaries_and_retained"]=sum(
        sha in row["read_write_mixed_boundaries_and_retained_same_build"].split() for row in csv.DictReader(pressure))
summary["deduplicated_across_builds"]=json.loads((base/"results/verified-totals.json").read_text())
save_status()
items={}
def add(p,name):
    if p.is_file():items[name]=p
for file in [out/"batch-start.json",out/"upstream-at-launch.json",out/"upstream-ref.json",out/"continuing-on-new-main.json",out/"native-reuse.json",out/"requested-main.txt",out/"main-version.json",out/"main-live-verified.json",out/"current-status.json",out/"main-campaign.jsonl",out/"build.log"]:
    add(file,"results/"+file.name)
for row in ledger:
    p=Path(row["log"])
    if row["label"] not in ("pressure-One-API",):add(p,"results/"+p.name)
for extra in ("deferred-to-next-batch.json","binary-version.txt","binary-sha256.txt","mindshub-submodule.json","mindshub-component-licenses.json","upstream-live-ref-1038.json","pressure-dimensions.json","pressure-dimensions-totals.json","100-project-coverage.csv","counts.json","native-schema-probes.jsonl","pinned-schema-inventory.jsonl","ref-recheck.txt","ref-recheck.time","graphiti-contracts-02.log"):
    add(out/extra,"results/"+extra)
for filename in ("native-build-receipt.json","native-replay-layout.json","previous-workload-checkpoint.json","tested-source-licenses.json","tested-patch-application.json","engine-build-provenance.json","100-project-adaptations.json","mlflow-spill-recovery.json"):
    add(out/filename,"results/"+filename)
add(out/"spill-space-maintenance.jsonl","results/spill-space-maintenance.jsonl")
add(out/"upstream-observations.jsonl","results/upstream-observations.jsonl")
for p in out.glob("journal-audit-*.json"):add(p,"results/"+p.name)
add(out/"retired-log-archives.json","results/retired-log-archives.json")
add(out/"earliest-retired-database-archive.json","results/earliest-retired-database-archive.json")
add(out/"native-archive-replay.json","results/native-archive-replay.json")
add(out/"archived-completed-bytecode.jsonl","results/archived-completed-bytecode.jsonl")
add(base/"bench/archive_completed_bytecode.py","catalog/archive_completed_bytecode.py")
for folder in ("agentsbuilder-content-width","metagpt-skill-documents","archon-session-width","chatbox-history-payload","superagi-large-records","kag-large-records","everos-large-records","evidently-large-records","everos-latest-completed"):
    for p in (out/folder).glob("*"):
        if p.suffix in (".patch",".log",".json"):add(p,str(p.relative_to(root)))
for pattern in ("sweep_hayhooks_contract_*/*.log","sweep_llama_payload_outcome_*/*.log","sweep_agentsbuilder_content_*/*.log","sweep_metagpt_documents_*/*.log","sweep_hayhooks_leases_*/*.log","sweep_pezzo_reads_*/*.log","sweep_archon_session_*/*.log","sweep_chatbox_history_*/*.log"):
    for p in out.glob(pattern):add(p,str(p.relative_to(root)))
for p in (out/"serviette-document-query").glob("*"):
    if p.suffix in (".patch",".log"):add(p,str(p.relative_to(root)))
for glob in ("sweep_serviette_document_query_*/*.log","sweep_graph_payload_outcome_*/*.log","sweep_evidently_snapshots_*/*-pytest.log"):
    for p in out.glob(glob):add(p,str(p.relative_to(root)))
for p in (out/"dbgpt-history-width").glob("*"):
    if p.suffix in (".patch",".log"):add(p,str(p.relative_to(root)))
for p in (out/"streamer-product-width").glob("*.patch"):add(p,str(p.relative_to(root)))
for p in out.glob("sweep_streamer_name_width_*/*-*.log"):add(p,str(p.relative_to(root)))
for p in (out/"promptfoo-evaluation-integrity").glob("*.log"):add(p,str(p.relative_to(root)))
for p in out.glob("check-promptfoo-*.log"):add(p,str(p.relative_to(root)))
for p in out.glob("mlflow-spill-recovery-*.json"):add(p,"results/"+p.name)
for p in out.glob("ref-*.txt"):add(p,"results/"+p.name)
for p in out.glob("ref-*.time"):add(p,"results/"+p.name)
for p in out.glob("native_*/*.log"):add(p,str(p.relative_to(root)))
for p in out.glob("sweep_*_field_*/*-limit.log"):add(p,str(p.relative_to(root)))
for p in (root/"bench").glob("*.sh"):add(p,"bench/"+p.name)
for p in out.glob("functional-*.log"):add(p,"results/"+p.name)
for p in sorted(out.glob("*/*")):
    if p.suffix in [".json",".jsonl"] and p.is_file():
        add(p,str(p.relative_to(root)))
for p in (root/"bench").glob("*.py"):add(p,"bench/"+p.name)
for p in (base/"matrixone-sqlalchemy").glob("*"):
    if p.suffix in (".py",".toml"):add(p,"matrixone-sqlalchemy/"+p.name)
for p in (base/"results/app-patches").glob("*.patch"):add(p,"patches/"+p.name)
for p in (out/"app-patches").glob("*.patch"):add(p,"patches/"+p.name)
for receipt in (out/"dependency-lock-patches").glob("*.json"):
    lock=json.loads(receipt.read_text())
    if lock.get("companion_patch"):
        p=receipt.with_name(lock["companion_patch"])
        assert hashlib.sha256(p.read_bytes()).hexdigest()==lock["companion_patch_sha256"]
        add(p,"patches/dependency-locks/"+p.name)
for p in (root/"bench").glob("*.php"):add(p,"bench/"+p.name)
for f in ("composer.json","composer.lock"):add(root/"php-geoflow"/f,"php-geoflow/"+f)
for p in (root/"bench").glob("*.ts"):add(p,"bench/"+p.name)
for p in (root/"bench").glob("*.cjs"):add(p,"bench/"+p.name)
for p in (root/"npm-prisma5").glob("*.prisma"):add(p,"npm-prisma5/"+p.name)
for p in out.glob("case_anythingllm*/matrixone-schema.sql"):add(p,str(p.relative_to(root)))
for ext in ("*.rs","*.mjs"):
    for p in (root/"bench").glob(ext):add(p,"bench/"+p.name)
for f in ("Cargo.toml","Cargo.lock"):add(root/"rust-openfang"/f,"rust-openfang/"+f)
for f in ("go.mod","go.sum"):add(root/"go-openagent"/f,"go-openagent/"+f)
for p in (root/"bench").glob("*.go"):add(p,"bench/"+p.name)
add(base/"results/memos-main-export/memos.patch","patches/MemOS.patch")
for name in ("github-app-candidates.csv","github-implementation-evidence.jsonl"):add(base/"results"/name,"catalog/"+name)
for filename in ("package.json","package-lock.json"):
    for kit in sorted(root.glob("npm-*")):
        add(kit/filename,kit.name+"/"+filename)
for p in out.glob("case_*/*-bisheng-*.log"):add(p,str(p.relative_to(root)))
for p in out.glob("case_*/*-label-*.log"):add(p,str(p.relative_to(root)))
for filename in ("launch.log","build-first-attempt.log"):
    add(out/filename,"results/"+filename)
for f in ("verified-source-load-results.csv","exact-source-pressure-pairs.json","project-test-boundaries.csv","project-resource-measurements.csv","project-load-results.csv","project-load-by-build.jsonl","verified-project-history.csv","verified-pressure-dimensions.csv","verified-totals.json"):add(base/"results"/f,"catalog/"+f)
add(base/"bench/report_resource_samples.py","catalog/report_resource_samples.py")
add(base/"bench/report_boundaries.py","catalog/report_boundaries.py")
add(base/"bench/project_load_report.py","catalog/project_load_report.py")
add(base/"bench/exact_load_summary.py","catalog/exact_load_summary.py")
add(base/"bench/verify_business_journals.py","catalog/verify_business_journals.py")
add(base/"bench/verified_history.py","catalog/verified_history.py")
add(base/"bench/source_revision_coverage.py","catalog/source_revision_coverage.py")
add(base/"bench/build_pinned_successor.py","catalog/build_pinned_successor.py")
add(base/"bench/retired_native.py","catalog/retired_native.py")
add(base/"bench/reclaim_checkout_space.py","catalog/reclaim_checkout_space.py")
for p in (out/"promptfoo-evaluation-integrity").glob("*.patch"):add(p,str(p.relative_to(root)))
for p in out.glob("*-field-compatibility/*.patch"):add(p,str(p.relative_to(root)))
for p in (out/"shoppinggpt-catalog").glob("*.patch"):add(p,str(p.relative_to(root)))
for p in (out/"lmnr-project-integrity").glob("*"):
    if p.suffix in {".patch",".sql"}:add(p,str(p.relative_to(root)))
for p in out.glob("check-sweep_lmnr_project_integrity_*.log"):add(p,str(p.relative_to(root)))
for p in out.glob("check-astrbot-preference-reads*.log"):add(p,str(p.relative_to(root)))
add(out/"check-labelstudio-sqlite-payload.log","results/check-labelstudio-sqlite-payload.log")
for p in out.glob("sweep_langtrace_prompt_migration_*/*.sql"):add(p,str(p.relative_to(root)))
for p in out.glob("check-sweep_langtrace_prompt_migration_*.log"):add(p,str(p.relative_to(root)))
for p in (out/"workload-sources").glob("*"):
    if p.is_file():add(p,"results/workload-sources/"+p.name)
for p in (out/"package-versions").glob("*.txt"):add(p,"results/package-versions/"+p.name)
for p in out.glob("steady-smoke-*.log"):add(p,"results/"+p.name)
for p in out.glob("build-*-workload.log"):add(p,"results/"+p.name)
for p in out.glob("case_*/*-schema.sql"):add(p,str(p.relative_to(root)))
for p in (out/"pinned-schemas").glob("*.sql"):add(p,"results/pinned-schemas/"+p.name)
for p in (base/"matrixone-langchain").glob("*"):
    if p.suffix in (".py",".toml"):add(p,"matrixone-langchain/"+p.name)
archive=root/("matrixone-main-"+sha[:8]+"-results.zip")
tmp=archive.with_suffix(".tmp")
with zipfile.ZipFile(tmp,"w",compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
    checks={}
    for n,p in sorted(items.items()):
        digest=hashlib.sha256()
        with p.open("rb") as source,z.open(n,"w",force_zip64=True) as dest:
            remaining=os.fstat(source.fileno()).st_size
            while remaining:
                chunk=source.read(min(remaining,1024*1024))
                if not chunk:raise IOError(f"Archived file was shortened while reading: {p}")
                digest.update(chunk)
                dest.write(chunk)
                remaining-=len(chunk)
        checks[n]=digest.hexdigest()
    z.writestr("manifest-sha256.json",json.dumps(checks,indent=2))
with zipfile.ZipFile(tmp) as z:
    assert json.loads(z.read("manifest-sha256.json"))==checks
    for n,digest in checks.items():
        with z.open(n) as member:
            assert hashlib.file_digest(member,"sha256").hexdigest()==digest
tmp.replace(archive)
with archive.open("rb") as sealed:
    archive_digest=hashlib.file_digest(sealed,"sha256").hexdigest()
tmp_receipt=out/"checkpoint-digest.part"
tmp_receipt.write_text(json.dumps(dict(file=archive.name,build=sha,sha256=archive_digest,member_count=len(checks)+1,
    bytes=archive.stat().st_size,all_members_sha256_verified=True,progress_as_of=summary["progress_as_of"]),indent=2))
tmp_receipt.replace(out/"checkpoint-digest.json")
print(len(cases),archive.name)

# A queue-owned checkpoint runs only after the current workload and cold readback have ended.
# The old queue relinquishes its pipeline lock at this boundary when its successor is ready.
snapshot_lock.close()
if root.name=="batch-275030e3":
    parent=(Path("/proc")/str(os.getppid())/"cmdline").read_bytes().split(b"\0")
    if any(Path(os.fsdecode(a)).name=="lifecycle_queue.py" for a in parent if a):
        code=subprocess.run([root/"venv/bin/python",root/"bench/old_phase_boundary.py"],cwd=root).returncode
        if code==75:
            sys.exit(75)

parent=(Path("/proc")/str(os.getppid())/"cmdline").read_bytes().split(b"\0")
parent_programs={Path(os.fsdecode(a)).name for a in parent if a}
if parent_programs & {"extended_load_queue.py","pair_pipeline.py","drain_ready.py"}:
    if (base/"current-batch").resolve()==root and summary["deduplicated_across_builds"].get("delivered_source_with_read_write_mixed_and_reconciled_capacity")==100:
        ledger_file=out/"main-campaign.jsonl"
        while True:
            previous_length=ledger_file.stat().st_size
            subprocess.run([root/"venv/bin/python",root/"bench/payload_queue.py"],cwd=root,check=True)
            if ledger_file.stat().st_size==previous_length:break
        subprocess.run([sys.executable,root/"bench/checkpoint.py"],cwd=root,check=True)
        with (out/".checkpoint.lock").open("a") as finish:
            fcntl.flock(finish,fcntl.LOCK_EX)
            subprocess.run(["python3",base/"bench/package_completed_campaign.py"],check=True)
            if json.loads((base/"results/completed-campaign.json").read_text())["projects"]!=100:
                raise RuntimeError("The final archive does not cover all 100 application revisions")
        sys.exit(75)
    successor=base/"results/successor-batch.json"
    if successor.exists():
        candidate=json.loads(successor.read_text())
        target_out=base/candidate["target"]/"results"
        required=candidate.get("finish_capacity_stage")
        if candidate["previous"]==root.name and required:
            ready=any(json.loads(result.read_text()).get("verified_write_acks",0)>0 for result in out.glob(required+"*/readback.json"))
            if not ready:sys.exit(0)
        if candidate["previous"]==root.name and candidate.get("build_at_phase_boundary") and (target_out/"native-build-running.json").exists():
            import time
            builder=json.loads((target_out/"native-build-running.json").read_text())
            stamp=target_out/"previous-workload-checkpoint.json"
            stamp.write_text(json.dumps(dict(build=sha,checked=datetime.now(timezone.utc).isoformat(),source="queue checkpoint after previous application recovery",completed_capacity_stage=required)))
            while not (target_out/"binary-sha256.txt").is_file() and not (target_out/"native-build-failed.json").is_file():
                pid=Path("/proc")/str(builder["pid"])/"cmdline"
                try:active=b"build_pinned_successor.py" in pid.read_bytes()
                except OSError:active=False
                if not active:break
                time.sleep(2)
        if candidate["previous"]==root.name and (target_out/"binary-sha256.txt").exists():
            notice={"previous":sha,"target":candidate["commit"],"reason":"verified new build ready after completed workload and recovery"}
            (out/"continuing-on-new-main.json").write_text(json.dumps(notice))
            sys.exit(75)
    if "pair_pipeline.py" in parent_programs:
        subprocess.run([root/"venv/bin/python",root/"bench/payload_queue.py"],cwd=root,check=True)
        result=subprocess.run([root/"venv/bin/python",root/"bench/drain_ready.py"],cwd=root)
        if result.returncode==75:sys.exit(75)
        result.check_returncode()
    if "extended_load_queue.py" in parent_programs:
        subprocess.run([root/"venv/bin/python",root/"bench/adaptive_queue.py"],cwd=root,check=True)
