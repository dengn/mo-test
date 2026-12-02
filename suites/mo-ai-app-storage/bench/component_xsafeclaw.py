import importlib
import os
import sys
import types
from pathlib import Path

async def exercise(url,out,kind):
    """XSafeClaw's FastAPI spending-budget routes persist separate limits per runtime platform and reject a negative limit. A fresh engine reads back the committed budget configuration."""
    root=Path(__file__).resolve().parents[1]
    src=root/"sources/xsafeclaw/src"
    sys.path.insert(0,str(src))
    os.environ["DATA_DIR"]=str(out/"xsafeclaw-data")
    os.environ["DATABASE_URL"]=url
    from xsafeclaw import database
    from xsafeclaw.config import settings
    from fastapi import HTTPException
    parent="xsafeclaw.api"
    if parent not in sys.modules:
        package=types.ModuleType(parent)
        package.__path__=[str(src/"xsafeclaw/api")]
        sys.modules[parent]=package
    name="xsafeclaw.api.routes"
    if name not in sys.modules:
        routes=types.ModuleType(name);routes.__path__=[str(src/"xsafeclaw/api/routes")]
        sys.modules[name]=routes
    stats=importlib.import_module(name+".stats")
    stats._OPENCLAW_DIR=out/"unconfigured-runtime"
    settings.database_url=url
    await database.init_db()
    async with database.get_db_context() as session:
        for runtime,cost in (("hermes",12.5),("nanobot",30.0)):
            result=await stats.update_runtime_budget(runtime,stats.RuntimeBudgetUpdate(maxCost=cost,periodValue=2,periodUnit="day"),session)
            assert result["maxCost"]==cost
        try:
            await stats.update_runtime_budget("hermes",stats.RuntimeBudgetUpdate(maxCost=-1),session)
        except HTTPException as exc:
            assert exc.status_code==422
        else:raise AssertionError("negative spending limit accepted")
    await database.close_db()
    async with database.get_db_context() as session:
        saved=(await stats.list_runtime_budgets(session))["budgets"]
        receipt={r["platform"]:[r["maxCost"],r["periodValue"],r["periodUnit"]] for r in saved}
        assert receipt=={"openclaw":[None,24,"hour"],"hermes":[12.5,2,"day"],"nanobot":[30.0,2,"day"]},receipt
    await database.close_db()
    return receipt
