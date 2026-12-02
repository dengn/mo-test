import os,sys
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """DeepTutor reading-quiz reward persistence. Award and improve chapter stars, reject lower scores, reopen and validate per-book totals."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/deeptutor"))
    from deeptutor.services.session.sqlite_store import SQLiteSessionStore
    uri=make_url(url)
    if kind=="matrixone":
        os.environ["DEEPTUTOR_REWARD_MATRIXONE_URL"]=uri.set(drivername="matrixone+pymysql").render_as_string(hide_password=False)
    else:os.environ.pop("DEEPTUTOR_REWARD_MATRIXONE_URL",None)
    other=out/(kind+"-other-sessions.sqlite")
    store=SQLiteSessionStore(other)
    results=[]
    for book,loc,stars in [("数学",3,2),("阅读",1,4),("数学",3,5),("数学",3,1),("数学",1,2)]:
        r=await store.upsert_reading_quiz_reward(book,loc,stars)
        results.append([r["locator"],r["stars"],r["awarded"]])
    assert results[-2]==[3,5,False]
    if kind=="matrixone":store._matrixone_rewards.engine.dispose()
    store=SQLiteSessionStore(other)
    totals=await store.reading_quiz_reward_totals(["数学","阅读","缺失","数学"])
    chapters=[[r["locator"],r["stars"]] for r in await store.list_reading_quiz_rewards("数学")]
    assert totals=={"数学":7,"阅读":4} and chapters==[[1,2],[3,5]]
    if kind=="matrixone":store._matrixone_rewards.engine.dispose()
    return [results,totals,chapters]
