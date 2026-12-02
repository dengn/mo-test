from pathlib import Path
import os
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
async def exercise(url,out,kind):
    """PySpur FastAPI output artifact routes, generated public file IDs, downloads, delete and reopen."""
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    uri=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql")
    os.environ["SQLITE_OVERRIDE_DATABASE_URL"]=uri.render_as_string(hide_password=False)
    from pyspur.api import output_file_management as api
    from pyspur.models.output_file_model import OutputFileModel
    import importlib, pkgutil, pyspur.models
    for entry in pkgutil.iter_modules(pyspur.models.__path__):
        if entry.name.endswith("_model"):
            importlib.import_module("pyspur.models."+entry.name)
    engine=create_engine(uri)
    # Deleting an output artifact cascades through the workflow run relationship.
    for name in ("workflows","workflow_versions","datasets","output_files","runs"):
        OutputFileModel.metadata.tables[name].create(engine)
    app=FastAPI();app.include_router(api.router)
    def dep():
        with Session(engine) as s:yield s
    app.dependency_overrides[api.get_db]=dep
    paths=[]
    with Session(engine) as s:
        for i in range(3):
            path=out/f"output-{i}-{kind}.txt";path.write_text(f"生成 {i}")
            row=OutputFileModel(file_name=f"answer-{i}.txt",file_path=str(path))
            s.add(row);s.commit();s.refresh(row)
            assert row.id.startswith("OF")
            paths.append(row.id)
    engine.dispose()
    engine=create_engine(uri)
    with TestClient(app) as client:
        rows=client.get("/").json()
        assert {r["id"] for r in rows}==set(paths)
        for i,id_ in enumerate(paths):
            assert client.get(f"/{id_}/").json()["file_name"]==f"answer-{i}.txt"
            assert client.get(f"/{id_}/download/").text==f"生成 {i}"
        assert client.delete(f"/{paths[1]}/").status_code==200
        assert client.get(f"/{paths[1]}/").status_code==404
    engine.dispose()
    return [r["file_name"] for r in sorted(rows,key=lambda r:r["file_name"])]
