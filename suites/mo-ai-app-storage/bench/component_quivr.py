import contextlib,json,os,subprocess,sys
from pathlib import Path
from sqlalchemy.engine import make_url,URL
REFERENCE_BACKEND="postgres"
async def exercise(url,out,kind):
    """Quivr's configuration-search campaign opens its own study, suggests retrieval depths and ranks three locally supplied quality, cost and latency measurements. A fresh process verifies the Pareto frontier, trials and confirmations against PostgreSQL."""
    root=Path(__file__).resolve().parents[1]
    receipt=out/(kind+"-ranking.json")
    with contextlib.ExitStack() as stack:
        if kind=="postgres":
            os.environ["XDG_RUNTIME_DIR"]=str(out)
            import psycopg
            from pgserver import get_server
            p=get_server(out/"pg-ref",cleanup_mode="stop");stack.callback(p.cleanup)
            info=p.get_postmaster_info()
            target=URL.create("postgresql",username="postgres",database="postgres",query={"host":str(info.socket_dir),"port":str(info.port)}).render_as_string(hide_password=False)
            with psycopg.connect(target,autocommit=True) as conn:
                conn.execute("CREATE SCHEMA eval_optuna")
        else:target=make_url(url).set(drivername="matrixone+pymysql").render_as_string(hide_password=False)
        for phase in ("warm","cold"):
            subprocess.run([sys.executable,root/"bench/quivr_case.py",phase],env=dict(os.environ,QUIVR_STUDY_URL=target,APP_RECEIPT=str(receipt)),cwd=root,check=True,timeout=120)
    return json.loads(receipt.read_text())
