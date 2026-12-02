import os,sys,time
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Hermes Agent CLI goal lifecycle. Save an active goal, pause and clear it, reopen the store, and preserve an independent session."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/hermesagent"))
    target=out/("profile-"+kind);target.mkdir(exist_ok=True)
    os.environ["HERMES_HOME"]=str(target)
    if kind=="matrixone":
        os.environ["HERMES_GOAL_MATRIXONE_URL"]=make_url(url).set(drivername="matrixone+pymysql").render_as_string(hide_password=False)
    else:os.environ.pop("HERMES_GOAL_MATRIXONE_URL",None)
    from hermes_cli import goals
    for i in (1,2):
        goals.save_goal(str(i),goals.GoalState(goal=f"问题 {i}",max_turns=8,created_at=1))
    state=goals.load_goal("1")
    assert state and state.goal=="问题 1"
    state.status="paused";state.turns_used=3
    goals.save_goal("1",state)
    goals.clear_goal("1")
    if kind=="matrixone":
        from hermes_cli.matrixone_goals import goal_metadata
        goals._goal_metadata().engine.dispose();goal_metadata.cache_clear()
    else:
        from persistence_assembly import close_all_stores
        close_all_stores()
    result=[]
    for i in (1,2):
        state=goals.load_goal(str(i))
        assert state is not None
        result.append([state.goal,state.status,state.turns_used])
    assert result==[["问题 1","cleared",3],["问题 2","active",0]]
    return result
