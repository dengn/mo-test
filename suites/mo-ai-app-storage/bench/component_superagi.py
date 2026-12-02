import datetime
from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from superagi.models.agent_execution import AgentExecution
from superagi.models.agent_execution_feed import AgentExecutionFeed

async def exercise(url,out,kind):
    """SuperAGI execution token accounting, grouped tool-response feed, status lookup and cold readback."""
    u=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql")
    engine=create_engine(u)
    for model in (AgentExecution, AgentExecutionFeed):model.__table__.create(engine)
    with Session(engine) as session:
        run=AgentExecution(agent_id=7,name="训练",status="RUNNING",current_feed_group_id="group-a")
        session.add(run);session.commit()
        rid=run.id
        for i in range(6):
            AgentExecution.update_tokens(session,rid,i+10)
            session.add(AgentExecutionFeed(agent_execution_id=rid,role="system",feed=("Tool lookup "+str(i)),feed_group_id="group-a",created_at=datetime.datetime(2026,1,1,0,0,i)))
        session.commit()
    engine.dispose()
    engine=create_engine(u)
    with Session(engine) as session:
        run=AgentExecution.find_by_id(session,rid)
        last=AgentExecutionFeed.get_last_tool_response(session,rid,"lookup")
        messages=[(r.role,r.feed) for r in AgentExecutionFeed.fetch_agent_execution_feeds(session,rid)]
        result=dict(name=run.name,calls=run.num_of_calls,tokens=run.num_of_tokens,last=last,messages=messages)
        assert (run.num_of_tokens,run.num_of_calls,last)==(75,6,"Tool lookup 5")
        assert messages==[("system","Tool lookup "+str(i)) for i in range(6)]
    engine.dispose()
    return result
