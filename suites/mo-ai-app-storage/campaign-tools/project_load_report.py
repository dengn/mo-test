"""Build one auditable cross-batch row for each repository, preserving per-build distinctions."""
import csv
import json
from pathlib import Path
import tempfile
base=Path(__file__).resolve().parents[1]
out=base/"results"
def capacity_result_kind(boundary,verified_admission=None):
    if verified_admission:return "待执行和执行中任务达到应用准入上限，参见原生后端对照"
    text=(boundary or "").lower()
    if not text:return ""
    if "three 15 second intervals" in text:return "同一写并发持续降速时的容量下界"
    if "error" in text:return "应用或数据库报错前已确认的容量下界"
    if "reserve" in text or "headroom" in text:return "保留测试环境资源时的容量下界"
    if "budget" in text or "doubled" in text or "harness" in text:return "达到测试时长或数据量目标时的容量下界"
    return "按原始停止条件确认的容量下界"

with (out/"github-app-candidates.csv").open() as source:
    repos=[r["project"] for r in csv.DictReader(source)]
records={repo.lower():[] for repo in repos}
with (out/"verified-pressure-dimensions.csv").open() as source:
    complete={r["project"].lower():r.get("read_write_mixed_boundaries_and_retained_same_build","") for r in csv.DictReader(source)}
for file in sorted(base.glob("batch-*/results/100-project-coverage.csv")):
    folder=file.parent
    build=folder/"main-version.json";detail=folder/"pressure-dimensions.json"
    if not build.is_file() or not detail.is_file():continue
    meta=json.loads(build.read_text());sha=meta["commit"]
    if len(sha)!=40 or folder.parent.name!="batch-"+sha[:8]:continue
    dims={r["project"].lower():r for r in json.loads(detail.read_text())}
    payloads={}
    history_by_payload={}
    for proof_path in sorted(folder.glob("payload_*/boundary.json"),key=lambda p:p.stat().st_mtime_ns):
        proof=json.loads(proof_path.read_text())
        if proof.get("build")==sha and proof.get("project"):
            record=dict(**proof,evidence=str(proof_path.relative_to(base)))
            if proof["project"]=="labelstudio":
                levels=json.loads(proof_path.with_name("levels.json").read_text())
                other=folder/levels[-1]["folder"]/"sqlite-reference-payload.json"
                if other.is_file():
                    native=levels[-1]
                    check=json.loads(other.read_text())
                    record.update(reference_backend=check["reference"],reference_cold_verified_bytes=check["bytes"],
                                  reference_evidence=str(other.relative_to(base)),native_error=check["native_error"],
                                  earlier_successes_rechecked=len(native.get("retained_after_rejection",[])))
            history_by_payload.setdefault(proof["project"],[]).append(record)
            payloads[proof["project"]]=record
    with file.open() as f:
        for row in csv.DictReader(f):
            repo=row["project"].lower();scope=row["verified_feature"];proof=row["functional_proof"]
            if repo not in records or not proof or not (folder.parent/proof).is_file():continue
            d=dims[repo];profiles=d["shared_profiles"];rates={};periods=[];events=set()
            width=max((x["largest_error_free_width"] for x in profiles.values()),default=0)
            stress=row["pressure_readback"]
            if stress:
                path=folder/stress
                stages=next((path.parent/n for n in ("phases.json","pressure.json","levels.json") if (path.parent/n).is_file()),None)
                for stage in (json.loads(stages.read_text()) if stages else []):
                    if not isinstance(stage,dict):continue
                    clients=stage.get("clients",stage.get("Clients"));profile=stage.get("profile",stage.get("Profile","vector-top-k"))
                    rate=next((stage[k] for k in ("ops_s","qps","goodput_per_second") if k in stage),None)
                    errs=stage.get("errors",stage.get("Errors"))
                    if clients is not None and errs==0 and isinstance(rate,(int,float)) and rate>rates.get(profile,{}).get("rate",0):
                        rates[profile]=dict(clients=clients,rate=round(rate,2),p95_ms=stage.get("p95_ms",stage.get("P95ms")))
                    env=stage.get("environment_before",{})
                    events.update(env.get("other_processes",{}))
                    if env.get("at"):periods.append(env["at"])
            verified=d.get("retained_writes_or_vectors") or 0
            cap_proof=next((e for e in d["evidence"] if "sweep_capacity_" in e),None)
            if not cap_proof and d.get("retained_boundary") and verified:cap_proof=stress
            load_scope=""
            for e in [stress, cap_proof]:
                if e and (folder/e).with_name("workload.json").is_file():
                    load_scope=json.loads((folder/e).with_name("workload.json").read_text())["scope"]
                    break
            sustained=None
            random_reads=None
            key=None
            if stress:
                shared_receipt=json.loads((folder/stress).read_text())
                key=shared_receipt.get("project") if isinstance(shared_receipt,dict) else None
                sampled=(folder/stress).with_name("random-reads.json")
                if sampled.is_file():
                    a=json.loads(sampled.read_text())
                    if a:
                        random_reads={k:a[-1].get(k) for k in ("clients","seconds","ack","errors","ops_s","p95_ms","p99_ms","distinct_lookup_keys","available_acknowledged_keys")}
                        random_reads["evidence"]=str(sampled.relative_to(base))
                soak=(folder/stress).with_name("sustained.json")
                if soak.is_file():
                    data=json.loads(soak.read_text())
                    if data:
                        v=data[-1]
                        sustained={k:v.get(k) for k in ("clients","seconds","ops_s","p95_ms","p99_ms","ack","errors")}
                        sustained["evidence"]=str(soak.relative_to(base))
            retention_method=""
            if cap_proof:
                retention_method="重连逐项核对已确认写入" if "sweep_capacity_" in cap_proof else "实存条数及重连后的近邻样本核对"
            client_model=None
            if stress:
                config_path=(folder/stress).with_name("client-config.json")
                if config_path.exists():
                    config=json.loads(config_path.read_text())
                    model=config.get("model")
                    if not model and key in {"geoflow","openfang","ogam","openclaw","orkas","deplao"}:
                        model="one synchronous application call per warm process"
                    client_model=dict(warm_processes=config.get("warm_processes"),cold_processes=config.get("cold_processes"),
                                      model=model,evidence=str(config_path.relative_to(base)))
            admission=None
            if key=="hayhooks" and cap_proof:
                for admission_path in sorted(folder.glob("sweep_hayhooks_admission_*/verified.json")):
                    check=json.loads(admission_path.read_text())
                    if check.get("build")==sha and Path(cap_proof).parent.name==check["source_capacity_stage"]:
                        admission=dict(check["matched"],reference=check["reference"],evidence=str(admission_path.relative_to(base)))
                        break
            rec=dict(admission=admission,application_clients=client_model,random_reads=random_reads,payload_history=history_by_payload.get(key,[]),retention_method=retention_method,workload_scope=load_scope,sustained=sustained, payload=payloads.get(key),sha=sha,version_time=meta["checked_at"],scope=scope,app_sha=row["tested_app_commit"],width=width,
                capacity=verified,boundary=d.get("retained_boundary"),rates=rates,phases=profiles,
                lifecycle=d.get("lifecycle_max_fully_verified_clients"),periods=periods,background=sorted(events),
                functional=str((folder.parent/proof).relative_to(base)),shared=str((folder/stress).relative_to(base)) if stress and profiles else "",
                retained=str((folder/cap_proof).relative_to(base)) if cap_proof else "",
                lifecycle_proof=str((folder/row["lifecycle_pressure"]).relative_to(base)) if row["lifecycle_pressure"] else "")
            records[repo].append(rec)
columns=["GitHub 项目","核验业务路径","应用提交","最新功能核验 MatrixOne SHA","最新功能证据","共享库最高无错在途请求数","该并发的 MatrixOne SHA","该构建各类负载的峰值操作/秒及 P95 毫秒（JSON）","共享库证据","独立容量实测最大条数","容量停止原因","该容量的 MatrixOne SHA","容量证据","同一 SHA 上已具备并发及容量证据","独立客户端生命周期最高无错并发","生命周期证据","该共享压测的业务操作","同一 SHA 完成读、写、混合停止边界及容量回读","持续混合负载实测（JSON）","字段大小逐档测试结果（JSON）","该最大容量的回读方法","对已写入数据的分散读取（JSON）","共享库业务客户端进程模型（JSON）"]
active=(base/"current-batch").resolve()
def index_for(filename):
    path=active/"results"/filename
    return {r["project"].lower():r for r in json.loads(path.read_text())} if path.is_file() else {}
adaptations=index_for("100-project-adaptations.json")
licenses=index_for("tested-source-licenses.json")
revised={}
for project,directory in (("openclaw/openclaw","openclaw"),("huggingface/chat-ui","chatui"),("andrew-yangy/gru-ai","gruai"),("orkas-ai/orkas","orkas"),("deepset-ai/hayhooks","hayhooks"),("scale3-labs/langtrace","langtrace")):
    possible=sorted(base.glob("batch-*/results/"+directory+"-field-compatibility/revisions.json"),key=lambda p:p.stat().st_mtime,reverse=True)
    digest=adaptations.get(project,{}).get("sha256")
    for proof in possible:
        if json.loads(proof.read_text()).get("after_patch_sha256")==digest:
            revised[project]=str(proof.relative_to(base))
            break
for repo,directory in (("hoanganhvu123/shoppinggpt","shoppinggpt-catalog"),("lmnr-ai/lmnr","lmnr-project-integrity"),("promptfoo/promptfoo","promptfoo-evaluation-integrity"),("peterh0323/streamer-sales","streamer-product-width"),("eosphoros-ai/db-gpt","dbgpt-history-width"),("pathwaycom/serviette","serviette-document-query")):
    for proof in sorted(base.glob("batch-*/results/"+directory+"/source-change.json")):
        change=json.loads(proof.read_text())
        if (change.get("after_functional") or change.get("regression")) and change["after_patch_sha256"]==adaptations.get(repo,{}).get("sha256"):
            revised[repo]=str(proof.relative_to(base))
versioned={}
pairs=out/"exact-source-pressure-pairs.json"
if pairs.is_file():
    for pair in json.loads(pairs.read_text()):versioned.setdefault(pair["project"].lower(),[]).append(pair)
columns.extend(["上游受测提交链接","适配方式","适配文件（证据包内路径）","适配文件 SHA256","此业务组件的许可证","许可证适用范围备注","补丁修订及回归证据","容量值性质","应用准入边界及恢复核验（JSON）","依赖锁文件补丁及校验（JSON）","应用字段精确上限核验","多条大输入组合压测及恢复证据（JSON）","已交付源码修订的读写混合边界和逐条容量回读（JSON）"])
with tempfile.NamedTemporaryFile(mode="w",dir=out,encoding="utf-8-sig",newline="",delete=False) as f:
    writer=csv.writer(f);writer.writerow(columns)
    for name in repos:
        data=records[name.lower()]
        if not data:writer.writerow([name]+[""]*(len(columns)-1));continue
        last=max(data,key=lambda x:x["version_time"]);shared=max(data,key=lambda x:(x["width"],x["version_time"]));cap=max(data,key=lambda x:(x["capacity"],x["version_time"]))
        life=max(data,key=lambda x:(x["lifecycle"] or 0,x["version_time"]))
        both=[r["sha"] for r in data if r["width"]>=2 and r["capacity"]>0 and r["boundary"]]
        soak=max((r for r in data if r["sustained"]),key=lambda r:r["version_time"],default=None)
        random_read=max((r for r in data if r["random_reads"]),key=lambda r:r["version_time"],default=None)
        sized=max((r for r in data if r["payload"]),key=lambda r:r["version_time"],default=None)
        adapter=adaptations.get(name.lower(),{})
        license=licenses.get(name.lower(),{})
        if adapter.get("app_commit")!=last["app_sha"]:adapter={}
        if license.get("app_sha")!=last["app_sha"]:license={}
        source_fields=[adapter.get("upstream"),adapter.get("integration"),adapter.get("artifact"),adapter.get("sha256"),
                       license.get("spdx"),license.get("scope"),revised.get(name.lower()),capacity_result_kind(cap["boundary"],cap.get("admission")),json.dumps(cap["admission"],ensure_ascii=False) if cap.get("admission") else ""]
        exact=""
        if name.lower()=="deepset-ai/hayhooks":
            evidence=sorted(base.glob("batch-*/results/sweep_hayhooks_payload_limits_*/verified.json"),key=lambda p:p.stat().st_mtime)
            if evidence:exact=str(evidence[-1].relative_to(base))
        if name.lower()=="scale3-labs/langtrace":
            evidence=sorted(base.glob("batch-*/results/sweep_langtrace_prompt_migration_*/verified.json"),key=lambda p:p.stat().st_mtime)
            if evidence:exact=str(evidence[-1].relative_to(base))
        if name.lower()=="peterh0323/streamer-sales":
            evidence=[p for p in base.glob("batch-*/results/sweep_streamer_name_width_*/verified.json") if json.loads(p.read_text()).get("candidate_sha256")==adapter.get("sha256")]
            if evidence:exact=str(max(evidence,key=lambda p:p.stat().st_mtime).relative_to(base))
        if name.lower()=="eosphoros-ai/db-gpt":
            evidence=[p for p in base.glob("batch-*/results/sweep_dbgpt_history_width_*/verified.json") if json.loads(p.read_text()).get("candidate_sha256")==adapter.get("sha256")]
            if evidence:exact=str(max(evidence,key=lambda p:p.stat().st_mtime).relative_to(base))
        multi=[]
        if name.lower()=="deepset-ai/hayhooks":
            multi=[str(path.relative_to(base)) for pattern in ("sweep_hayhooks_deployment_payload_*","sweep_hayhooks_snapshot_migration_*") for path in sorted(base.glob("batch-*/results/"+pattern+"/verified.json"))]
        source_fields.extend([json.dumps(adapter["dependency_lock_patches"],ensure_ascii=False) if adapter.get("dependency_lock_patches") else "",exact,json.dumps(multi,ensure_ascii=False) if multi else "",json.dumps(versioned[name.lower()],ensure_ascii=False) if name.lower() in versioned else ""])
        writer.writerow([name,last["scope"],last["app_sha"],last["sha"],last["functional"],shared["width"] or "",shared["sha"] if shared["width"] else "",json.dumps(shared["rates"],ensure_ascii=False) if shared["rates"] else "",shared["shared"],cap["capacity"] or "",cap["boundary"] or "",cap["sha"] if cap["capacity"] else "",cap["retained"]," ".join(both),life["lifecycle"] or "",life["lifecycle_proof"],shared["workload_scope"],complete[name.lower()],json.dumps(soak["sustained"],ensure_ascii=False) if soak else "",json.dumps(sized["payload"],ensure_ascii=False) if sized else "",cap["retention_method"],json.dumps(random_read["random_reads"],ensure_ascii=False) if random_read else "",json.dumps(shared["application_clients"],ensure_ascii=False) if shared["application_clients"] else "",*source_fields])
    summary=f.name
Path(summary).replace(out/"project-load-results.csv")
with tempfile.NamedTemporaryFile(mode="w",dir=out,encoding="utf-8",delete=False) as f:
    for name in repos:
        for r in records[name.lower()]:f.write(json.dumps(dict(project=name,**r),ensure_ascii=False)+"\n")
    details=f.name
Path(details).replace(out/"project-load-by-build.jsonl")

if pairs.is_file():
    from exact_load_summary import write_summary
    write_summary(base,json.loads(pairs.read_text()),adaptations,capacity_result_kind)
