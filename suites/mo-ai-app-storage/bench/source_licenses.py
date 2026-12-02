"""Identify upstream license blobs at the commits actually exercised in the application trials."""
import csv
import hashlib
import json
import os
from pathlib import Path
import subprocess
from project_catalog import names

root=Path(__file__).resolve().parents[1]
catalog=root.parent/"results"
worktrees={repo.lower():root/"sources"/key for key,repo in names.items() if (root/"sources"/key).is_dir()}
with (catalog/"project-load-results.csv").open(encoding="utf-8-sig") as source:
    commits={r["GitHub 项目"].lower():r["应用提交"] for r in csv.DictReader(source)}
markers={"MIT":("permission is hereby granted","mit license"),"Apache-2.0":("apache license","apache-2.0"),
         "BSD-3-Clause":("redistribution and use","bsd 3-clause"),"AGPL-3.0":("gnu affero","agpl-3.0"),
         "GPL-3.0":("gnu general public","gpl-3.0")}
evidence=[]
for row in csv.DictReader((catalog/"github-app-candidates.csv").open()):
    project=row["project"]
    tree=worktrees[project.lower()]
    revision=commits[project.lower()]
    def git(*args):
        return subprocess.check_output(["git","-C",tree,*args],env=dict(os.environ,GIT_NO_LAZY_FETCH="1"))
    files=git("ls-tree","--name-only",revision).decode().splitlines()
    candidates=[f for f in files if f.lower().startswith(("license","licence")) or f.lower()=="copying"]
    blobs=[]
    for name in candidates:
        object_name=revision+":"+name
        if git("cat-file","-t",object_name).strip()!=b"blob":continue
        data=git("show",object_name)
        matches=any(marker in data.lower().decode(errors="replace") for marker in markers[row["license"]])
        blobs.append(dict(path=name,git_blob=git("rev-parse",object_name).strip().decode(),
                          sha256=hashlib.sha256(data).hexdigest(),contains_expected_license_text=matches,
                          url=f"https://github.com/{project}/blob/{revision}/{name}"))
    if not any(r["contains_expected_license_text"] for r in blobs):raise RuntimeError(project)
    scope=None
    if project.lower()=="future-agi/future-agi":
        scope="Community metric prompt-validation path under futureagi/model_hub. LICENSE-EE applies to ee/ subtrees."
    if project.lower()=="mindsdb/mindshub":
        scope="Anton dispatch storage component only. See results/mindshub-component-licenses.json for nested repository licenses."
    evidence.append(dict(project=project,app_sha=revision,spdx=row["license"],blobs=blobs,scope=scope))
target=root/"results/tested-source-licenses.json"
tmp=target.with_suffix(".part")
tmp.write_text(json.dumps(evidence,ensure_ascii=False,indent=2))
tmp.replace(target)
