"""Reconcile only new Yarn classic resolution edges and perform a frozen installation of the driver closure."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import tempfile
from component_trial import dump
from js_lock_validation import digest,out,receipt,reports,root,save
from project_catalog import names

tools=Path(os.environ.get("CAMPAIGN_LOCK_TOOLS","/tmp/mo-ai-lock-managers/node_modules"))
yarn=tools/"yarn/bin/yarn.js"
def install(folder,frozen):
    args=["node",yarn,"install","--non-interactive","--ignore-scripts","--no-progress","--ignore-engines",
          "--cache-folder","/tmp/mo-ai-lock-yarn-cache","--registry","https://registry.npmjs.org"]
    if frozen:args.append("--frozen-lockfile")
    subprocess.run(args,cwd=folder,capture_output=True,text=True,check=True,timeout=120)
for key,manifest in (("helicone","valhalla/jawn/package.json"),("vane","package.json")):
    try:
        original,report=receipt(key,"yarn","yarn.lock",manifest)
        data=json.loads((root/"sources"/key/manifest).read_text())
        spec=data["dependencies"]["mysql2"]
        with tempfile.TemporaryDirectory() as temporary,(out/".measurement-window.lock").open("a") as gate:
            fcntl.flock(gate,fcntl.LOCK_SH)
            work=Path(temporary)
            fixture=work/"solve"
            frozen=work/"frozen"
            fixture.mkdir()
            frozen.mkdir()
            for d in (fixture,frozen):
                (d/"package.json").write_text(json.dumps(dict(name="database-lock-verification",version="1.0.0",private=True,dependencies=dict(mysql2=spec))))
            src=work/"original.lock"
            src.write_bytes(original)
            install(fixture,False)
            after=frozen/"yarn.lock"
            resolution=subprocess.check_output(["node",root/"bench/yarn_lock_edges.cjs",tools/"@yarnpkg/lockfile",src,fixture/"yarn.lock",after,spec],text=True)
            expected=after.read_bytes()
            install(frozen,True)
            assert after.read_bytes()==expected
            version=subprocess.check_output(["node","-e","require('mysql2/promise'); console.log(require('mysql2/package.json').version)"],cwd=frozen,text=True).strip()
            edges=json.loads(resolution)
            assert version==edges["driverVersion"]
            report.update(declared={"mysql2":spec},yarn_version="1.22.22",frozen_driver_closure_installed=True,driver_loaded=version,
                          resolution=edges,check_scope="All upstream resolution entries retained, targeted database dependency closure installed by Yarn classic under its frozen lockfile.")
            save(key,"yarn",original,after,report)
            print(key,"frozen",version,len(edges["added"]),flush=True)
    except Exception as exc:
        dump(reports/(key+"-yarn.json"),dict(project=names[key],package_manager="yarn",error=str(exc),details=str(getattr(exc,"stderr",""))[-1400:]))
        print(key,str(exc),flush=True)
