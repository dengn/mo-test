"""Pair application pressure and growing-volume proofs for the exact revision distributed to the user."""
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
import zipfile

def index(base,projects):
    active=(base/"current-batch").resolve()
    sys.path.insert(0,str(active/"bench"))
    from project_catalog import names,FOUNDATION
    catalog=active/"results/100-project-adaptations.json"
    if not catalog.exists():
        previous=sorted(base.glob("batch-*/results/100-project-adaptations.json"),key=lambda p:p.stat().st_mtime,reverse=True)
        if not previous:return {}
        catalog=previous[0]
    selected={r["project"].lower():r for r in json.loads(catalog.read_text())}
    result={k:[] for k in projects}
    for att in base.glob("batch-*/results/main-live-verified.json"):
        out=att.parent
        build=json.loads(att.read_text())
        sha=build["sha"]
        table=out/"100-project-coverage.csv"
        if out.parent.name!="batch-"+sha[:8] or not table.is_file():continue
        with table.open() as f:evidence={r["project"].lower():r for r in csv.DictReader(f)}
        archive=out.parent/("matrixone-main-"+sha[:8]+"-results.zip")
        manifest={}
        if archive.exists():
            with zipfile.ZipFile(archive) as z:manifest=json.loads(z.read("manifest-sha256.json"))
        def signed(p):
            return p.is_file() and manifest.get(str(p.relative_to(out.parent)))==hashlib.sha256(p.read_bytes()).hexdigest()
        revised_components={p.parent.name.split("-",1)[0] for p in out.glob("*-*/source-change.json")}
        revised_components.update(p.parent.name.removesuffix("-field-compatibility") for p in out.glob("*-field-compatibility/revisions.json"))
        ledger=out/"main-campaign.jsonl"
        historical=set()
        if signed(att) and signed(ledger):
            with ledger.open() as stream:
                for line in stream:
                    j=json.loads(line)
                    if j.get("main")==sha and j.get("exit")==0 and not j.get("guard"):
                        historical.add(j["label"])
        cases={}
        for path in sorted(out.glob("sweep_*/readback.json")):
            rec=json.loads(path.read_text())
            if not rec.get("verified_write_acks") or rec.get("build",sha)!=sha or rec.get("binary_sha256",build["binary_sha256"])!=build["binary_sha256"]:continue
            stage=path.parent.name
            legacy=re.fullmatch(r"sweep_(capacity_)?([a-z0-9]+)_"+sha[:8]+r"(?:_r[0-9]+)?",stage)
            key=rec.get("project") or (legacy.group(2) if legacy else None)
            if not key:continue
            binary_basis="workload-recorded-binary-sha256"
            if not rec.get("binary_sha256") or not rec.get("build"):
                if not legacy:continue
                mode="capacity" if legacy.group(1) else "shared"
                labels={"adaptive-"+mode+"-"+stage,mode+"-extended-"+key}
                if stage=="sweep_"+("capacity_" if mode=="capacity" else "")+key+"_"+sha[:8]:
                    labels.add("adaptive-"+mode+"-"+key)
                raw=path.with_name("levels.json" if mode=="capacity" else "phases.json")
                if not (historical & labels and signed(path) and signed(raw)):continue
                binary_basis="archived-successful-stage-ledger-and-native-service-attestation"
            repo=names.get(FOUNDATION.get(key,key),"").lower()
            app=selected.get(repo)
            functional=evidence.get(repo,{})
            if not app or not functional.get("functional_proof") or not (out.parent/functional["functional_proof"]).is_file() or functional.get("tested_app_commit")!=app["app_commit"]:continue
            wp=path.with_name("workload.json")
            workload=json.loads(wp.read_text()) if wp.exists() else {}
            if workload.get("tested_app_commit",app["app_commit"])!=app["app_commit"]:continue
            expected=app["sha256"]
            digest=workload.get("adapter_patch_sha256") or workload.get("adaptation_sha256")
            if expected:
                if digest==expected:basis="workload-recorded-source-sha256"
                elif digest:continue
                elif (key not in revised_components and manifest.get(app["artifact"])==expected and signed(path)
                      and signed(path.with_name("levels.json" if stage.startswith("sweep_capacity_") else "phases.json"))):
                    basis="unchanged-app-patch-in-verified-batch-archive"
                else:continue
            else:
                if digest:continue
                basis="upstream-application-revision-with-configured-storage"
            if path.parent.name.startswith("sweep_capacity_"):
                if not rec.get("boundary") or not rec.get("levels"):continue
                mode="capacity"
            else:
                phases=path.with_name("phases.json")
                if not phases.exists():continue
                rows=json.loads(phases.read_text())
                ended={r.get("profile") for r in rows if r.get("boundary")}
                successful={r.get("profile") for r in rows if r.get("ack",0)>0}
                if not {"read","write","mixed"}<=ended&successful:continue
                if not any(r.get("clients",0)>=2 and not r.get("errors") and r.get("ack",0)>0 for r in rows):continue
                mode="shared"
            cases.setdefault(repo,{})[mode]=dict(evidence=str(path.relative_to(base)),source_basis=basis,binary_basis=binary_basis)
        for repo,pair in cases.items():
            if set(pair)=={"capacity","shared"}:
                app=selected[repo]
                oracle=out.parent/evidence[repo]["functional_proof"]
                receipt=json.loads(oracle.read_text()) if oracle.suffix==".json" else {}
                if receipt.get("tested_app_commit",app["app_commit"])!=app["app_commit"]:continue
                if "adaptation_sha256" in receipt and receipt["adaptation_sha256"]!=app["sha256"]:continue
                if receipt.get("binary_sha256",build["binary_sha256"])!=build["binary_sha256"]:continue
                functional_proof=dict(evidence=str(oracle.relative_to(base)),source_basis=(
                    "functional-receipt-recorded-revision" if "tested_app_commit" in receipt else "pinned-upstream-functional-coverage-on-same-build"))
                result[repo].append(dict(build=sha,project=app["project"],app_commit=app["app_commit"],
                    adapter_sha256=app["sha256"],functional=functional_proof,shared=pair["shared"],capacity=pair["capacity"]))
    return result
