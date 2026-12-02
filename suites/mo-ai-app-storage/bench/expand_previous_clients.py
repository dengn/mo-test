"""Revisit earlier four-process synchronous clients after all candidate projects have a pressure result."""
import json
from component_trial import dump
import campaign as c

def step():
    totals=json.loads((c.R.parent/"results/verified-totals.json").read_text())
    if totals["pressure_readback_projects"]!=totals["candidate_projects"]:return False
    tag=c.sha[:8]
    for project in ("geoflow","deplao","orkas","openclaw"):
        primary=c.OUT/f"sweep_{project}_{tag}"
        revisions=c.OUT/(project+"-field-compatibility")/"revisions.json"
        if revisions.is_file():
            change=json.loads(revisions.read_text())
            if not change.get("shared_after"):continue
            primary=(c.OUT/change["shared_after"]).parent
        config=primary/"client-config.json"
        if not (primary/"readback.json").exists() or not config.exists():continue
        old=json.loads(config.read_text())
        if old["warm_processes"]>4 or old.get("worker_growth"):continue
        case=f"sweep_expanded_{project}_{tag}"
        folder=c.OUT/case
        label="expanded-clients-"+case
        if not (c.OUT/(label+".log")).exists():
            c.phase(label,c.py(project+"-venv","app_sweep.py",project,case),2400)
            return True
        info=folder/"client-comparison.json"
        if not (folder/"readback.json").is_file() or info.exists():continue
        def measurements(path):
            rows=json.loads((path/"phases.json").read_text())
            peak={}
            for profile in ("read","write","mixed"):
                valid=[r for r in rows if r["profile"]==profile and r["ack"] and not r["errors"]]
                if valid:
                    r=max(valid,key=lambda row:row["ops_s"])
                    peak[profile]={key:r.get(key) for key in ("clients","application_processes","ops_s","p95_ms","p99_ms")}
            return dict(peak=peak,client_configuration=json.loads((path/"client-config.json").read_text()),
                        readback=str((path/"readback.json").relative_to(c.OUT)))
        dump(info,dict(project=project,build=c.sha,initial=measurements(primary),expanded=measurements(folder)))
    return False
