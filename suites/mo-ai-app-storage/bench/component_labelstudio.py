import os,json,sys,subprocess
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Label Studio migrations, project/task/annotation creation and a project-scoped bulk label rename with cross-project and cold readback checks."""
    root=Path(__file__).resolve().parents[1];uri=make_url(url)
    repo=root/"sources/label-studio";data=out/("ls-"+kind);data.mkdir()
    receipt=out/(kind+"-labels.json")
    env=dict(os.environ,DJANGO_SETTINGS_MODULE="core.settings.label_studio",LATEST_VERSION_CHECK="false",PYTHONPATH=str(repo/"label_studio"),DJANGO_DB="sqlite" if kind=="sqlite" else "mysql",BASE_DATA_DIR=str(data),LABEL_CASE_JSON=str(receipt),LABEL_STUDIO_DISABLE_SIGNUP_WITHOUT_LINK="true",COLLECT_ANALYTICS="false",LABEL_STUDIO_SENTRY_DSN="",LABEL_STUDIO_FRONTEND_SENTRY_DSN="",LABEL_STUDIO_COPY_STATIC_DATA="false")
    if kind=="sqlite":env.update(DATABASE_NAME=uri.database)
    else:env.update(MYSQL_USER=uri.username,MYSQL_PASSWORD=uri.password,MYSQL_HOST=uri.host,MYSQL_PORT=str(uri.port),MYSQL_NAME=uri.database,LABEL_USE_PYMYSQL="1")
    for phase in ("warm","cold"):
        with (out/(kind+"-label-"+phase+".log")).open("w") as f:
            subprocess.run([sys.executable,str(root/"bench/labelstudio_case.py"),phase],cwd=repo/"label_studio",env=env,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=1500)
    return json.loads(receipt.read_text())
