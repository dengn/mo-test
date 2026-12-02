import json,os,subprocess,time
import campaign as c
def main():
    c.sha=json.loads(subprocess.check_output(c.py("venv","main_ready.py"),text=True))["sha"]
    c.env.update(OPENBLAS_NUM_THREADS="1",HF_HUB_OFFLINE="1",AGNO_TELEMETRY="false",TIKTOKEN_CACHE_DIR=str(c.R/"cache/one-api-tokenizers"))
    # Per-application sweeps run sequentially after the first 11 applications release the server.
    while not any(json.loads(line)["label"]=="payload-MemOS" for line in (c.OUT/"main-campaign.jsonl").read_text().splitlines()):time.sleep(3)
    for key in ("llama","basic","graph","superagi"):
        assert any(json.loads(p.read_text())["project"]==key for p in c.OUT.glob("case_*/verified.json"))
        if key=="superagi":c.env["PYTHONPATH"]=str(c.R/"sources/superagi")
        c.phase("pressure-extra-"+key,c.py(key+"-venv","app_sweep.py",key,"sweep_"+key+"_"+c.sha[:8]),1200)
    subprocess.run(["python3",str(c.R/"bench/checkpoint.py")],check=True)
if __name__=="__main__":main()
