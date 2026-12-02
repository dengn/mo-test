"""Check the MatrixOne-rejected Label Studio payload in the shipped SQLite backend."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from payload_fixture import material

def child(phase,receipt,size):
    import django
    django.setup()
    from django.db import connection
    from tasks.models import Annotation,Task
    from projects.models import Project
    assert connection.vendor=="sqlite"
    if phase=="write":
        project=Project.objects.get(title="label-project-0")
        value=material(size)
        task=Task.objects.create(project=project,data={"text":value})
        annotation=Annotation.objects.create(project=project,task=task,completed_by=project.created_by,
            result=[{"id":"p","type":"choices","from_name":"choice","to_name":"q","value":{"choices":["通过"]}}])
        receipt.write_text(json.dumps(dict(id=annotation.pk,bytes=size,sha256=hashlib.sha256(value.encode()).hexdigest())))
    else:
        expected=json.loads(receipt.read_text())
        row=Annotation.objects.select_related("task").get(pk=expected["id"])
        raw=row.task.data["text"].encode()
        assert len(raw)==size and hashlib.sha256(raw).hexdigest()==expected["sha256"] and row.result[0]["value"]=={"choices":["通过"]}
        receipt.write_text(json.dumps(dict(**expected,cold_verified=True,read_pid=os.getpid())))
    connection.close()

def main():
    root=Path(__file__).resolve().parents[1]
    out=root/"results"
    boundary=next(out.glob("payload_labelstudio_*/boundary.json"))
    last=json.loads(boundary.with_name("levels.json").read_text())[-1]
    assert not last["write_ack"] and "max_allowed_packet" in last["error"]
    size=last["bytes"]
    target=out/last["folder"]
    proof=target/"sqlite-reference-payload.json"
    if proof.exists() and json.loads(proof.read_text()).get("cold_verified"):return
    setup=next(p for p in out.glob("case_labelstudio_*/verified.json") if p.with_name("reference.sqlite").is_file())
    sqlite=setup.with_name("reference.sqlite")
    source=root/"sources/label-studio/label_studio"
    with tempfile.TemporaryDirectory(dir=target) as stage:
        folder=Path(stage)
        db=folder/"reference.sqlite"
        shutil.copyfile(sqlite,db)
        receipt=folder/"reference.json"
        env=dict(os.environ,PYTHONPATH=str(source),DJANGO_SETTINGS_MODULE="core.settings.label_studio",DJANGO_DB="sqlite",
                 DATABASE_NAME=str(db),BASE_DATA_DIR=str(folder),LATEST_VERSION_CHECK="false",COLLECT_ANALYTICS="false",
                 LABEL_STUDIO_SENTRY_DSN="",LABEL_STUDIO_FRONTEND_SENTRY_DSN="",LABEL_STUDIO_COPY_STATIC_DATA="false")
        for phase in ("write","read"):
            subprocess.run([sys.executable,__file__,phase,receipt,str(size)],cwd=source,env=env,check=True,timeout=160)
        result=json.loads(receipt.read_text())
        assert result["sha256"]==last["sha256"]
        result.update(reference="SQLite",source_database=str(sqlite.relative_to(root)),native_evidence=str(boundary.relative_to(root)),
                      native_error=last["error"],source_database_sha256=hashlib.sha256(sqlite.read_bytes()).hexdigest())
        tmp=proof.with_suffix(".part");tmp.write_text(json.dumps(result,indent=2));tmp.replace(proof)
if __name__=="__main__":
    if len(sys.argv)>1:child(sys.argv[1],Path(sys.argv[2]),int(sys.argv[3]))
    else:main()
