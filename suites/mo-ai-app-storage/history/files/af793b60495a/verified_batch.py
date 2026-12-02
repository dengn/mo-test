"""Replay application entry points on the independently attested native build."""
import json
import subprocess,sys
import campaign as c

def main():
    proof = subprocess.check_output(c.py("venv","main_ready.py"),text=True)
    (c.OUT/"main-live-verified.json").write_text(proof)
    c.sha = json.loads(proof)["sha"]
    tag = c.sha[:8]
    c.env.update(AGNO_TELEMETRY="false",OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1")
    def stage(label, environment, script, *args, budget=360, project=None):
        folder = c.R/"sources"/project if project else c.R
        if (c.OUT/(label+".log")).exists():
            rows=map(json.loads,(c.OUT/"main-campaign.jsonl").read_text().splitlines())
            return any(r["label"]==label and r["main"]==c.sha and r["exit"]==0 and not r["guard"] for r in rows)
        return c.phase(label, c.py(environment,script,*args),budget,folder=folder)
    mem = "memos_dec_app_"+tag
    pressure_only="--pressure" in sys.argv
    only=sys.argv[sys.argv.index("--case")+1] if "--case" in sys.argv else None
    if not pressure_only and only in (None,"MemOS") and stage("MemOS-warm","venv","memos_app.py",mem):
        stage("MemOS-cold","venv","memos_app.py",mem,"cold")
    cases = [
        ("Optuna","optuna-venv","optuna_trial.py",["optuna_main_"+tag],None),
        ("Optuna-Dashboard","optuna-venv","optuna_dashboard_trial.py",["optuna_main_dash_"+tag],None),
        ("OpenAI-Agents","agents-venv","async_sessions.py",["openai","session_main_oai_"+tag],None),
        ("Google-ADK","adk-venv","async_sessions.py",["adk","session_main_adk_"+tag],None),
        ("ChatterBot","chatterbot-venv","chatterbot_trial.py",["chat_main_"+tag],None),
        ("MLflow-3.7","mlflow37-venv","mlflow_trial.py",["mlflow_main_v37_"+tag],None),
        ("Qlib","qlib-venv","qlib_trial.py",["qlib_main_"+tag],"qlib"),
        ("Agno","agno-venv","agno_trial.py",["agno_main_"+tag],"agno"),
        ("LightRAG","rag-venv","lightrag_vectors.py",["rag_main_"+tag],None),
        ("One-API","venv","oneapi_trial.py",["oneapi_main_"+tag],None),
    ]
    if only:
        cases=[case for case in cases if case[0]==only]
        if not cases and only!="MemOS":raise ValueError(only)
    if pressure_only:
        rows=[json.loads(line) for line in (c.OUT/"main-campaign.jsonl").read_text().splitlines()]
        passed={label:any(r["label"]==label and r["exit"]==0 and r["main"]==c.sha for r in rows) for label, *_ in cases}
    else:
        passed = {label:stage(label,env,script,*args,project=project) for label,env,script,args,project in cases}
    if not pressure_only and only in (None,"MemOS") and not (c.OUT/"MemOS-contracts.log").exists():c.phase("MemOS-contracts",[str(c.R/"venv/bin/python"),"-m","pytest","-q",str(c.R/"bench/test_native_contracts.py")],360)
    if "--functional" in sys.argv:return
    apps=[("One-API","venv","oneapi_sweep.py",["oneapi_sweep_"+tag]),
          ("LightRAG","rag-venv","lightrag_pressure.py",["rag_main_pressure_"+tag]),
          ("Optuna","optuna-venv","optuna_pressure.py",["optuna_main_pressure_"+tag])]
    for label, env, script, args in apps:
        if passed[label]: stage("pressure-"+label,env,script,*args,budget=1200)
    for label,code,env in [("Optuna-Dashboard","dashboard","optuna-venv"),("MLflow-3.7","mlflow","mlflow37-venv"),("OpenAI-Agents","openai","agents-venv"),("Google-ADK","adk","adk-venv"),("ChatterBot","chatterbot","chatterbot-venv"),("Qlib","qlib","qlib-venv"),("Agno","agno","agno-venv")]:
        if passed[label]:
            db = "sweep_"+code+"_"+tag
            evidence=c.OUT/db/"readback.json"
            if not evidence.exists():
                stage("pressure-"+label,env,"app_sweep.py",code,db,budget=1200,project=code if code in ("qlib","agno") else None)
            if code=="mlflow" and (c.OUT/db/"run-ids.json").is_file():
                stage("reconcile-MLflow","venv","mlflow_reconcile.py",db)
    db="memos_dec_pressure_"+tag
    if stage("pressure-MemOS","venv","memos_pressure.py","pressure",db,budget=1200):
        stage("reconcile-MemOS","venv","memos_pressure.py","audit",db,budget=600)
    stage("volume-MemOS","venv","memos_volume.py","memos_dec_volume_"+tag,budget=800)
    stage("payload-MemOS","venv","memos_payload.py","run","memos_dec_payload_"+tag,budget=1800)

if __name__=="__main__":
    main()
