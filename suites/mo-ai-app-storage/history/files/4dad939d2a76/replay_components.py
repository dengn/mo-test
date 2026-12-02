"""Replay each earlier verified component on the new service and add fresh adapters to the same queue."""
import fcntl,json,os,subprocess,sys,time
from pathlib import Path
import campaign as c
from resources import resource_limit
from component_trial import dump
root=c.R
previous=root.parent/"batch-6674873f/results"
c.sha=json.loads(subprocess.check_output(c.py("venv","main_ready.py"),text=True))["sha"]
tag=c.sha[:8]
c.env.update(OPENBLAS_NUM_THREADS="1",OMP_NUM_THREADS="1",XDG_CACHE_HOME=str(root/"cache"),TIKTOKEN_CACHE_DIR=str(root/"cache/one-api-tokenizers"),DEEPVAL_TELEMETRY_OPT_OUT="YES",DEEPEVAL_TELEMETRY_OPT_OUT="YES",MEM0_TELEMETRY="false",AGNO_TELEMETRY="false",LANGFLOW_DO_NOT_TRACK="true",LANGFLOW_CACHE_DIR=str(root/"cache/langflow"),HF_HUB_OFFLINE="1",OTEL_SDK_DISABLED="true")
for script in sorted((root/"bench").glob("component_*.py")):
    key=script.stem.removeprefix("component_")
    if key in {"trial","sweeps"} or (sys.argv[1:] and key not in sys.argv[1:]):continue
    interpreter=root/(key+"-venv")/"bin/python"
    if not interpreter.exists():continue
    with (c.OUT/f".dispatch-functional-{key}.lock").open("a") as gate:
        fcntl.flock(gate,fcntl.LOCK_EX)
        if any(json.loads(p.read_text())["project"]==key for p in c.OUT.glob("case_*/verified.json")):continue
        suffix=1
        while (c.OUT/f"functional-{key}-{suffix:02}.log").exists():suffix+=1
        label=f"functional-{key}-{suffix:02}"
        c.env["PYTHONPATH"]=str(root.parent/"matrixone-sqlalchemy")
        if key in {"superagi","streamer","raggenie","xagent"}:c.env["PYTHONPATH"]+=os.pathsep+str(root/"sources"/key)
        c.env["LANGFLOW_CONFIG_DIR"]=str(c.OUT/(label+"-config"))
        if resource_limit(root) or (c.OUT/"continuing-on-new-main.json").exists():break
        c.phase(label,c.py(key+"-venv","component_trial.py",key,f"case_{key}_{tag}_{suffix}"),1800 if key == "labelstudio" else 500)
        subprocess.run(["python3",str(root/"bench/checkpoint.py")],check=True)
