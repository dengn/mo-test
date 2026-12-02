from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
async def exercise(url,out,kind):
    """Raggenie chat service saves primary and follow-up answers, feedback and reads per-context transcripts."""
    import os
    uri=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql")
    os.environ["DATABASE_URL"]=uri.render_as_string(hide_password=False)
    from app.models import connector,provider,environment,llmchat,user
    from app.utils.database import Base
    from app.services import llmchat as api
    from app.schemas import llmchat as dto
    engine=create_engine(uri)
    Base.metadata.create_all(engine.execution_options(isolation_level='AUTOCOMMIT'))
    with Session(engine) as db:
        en=environment.Environment(name="科研");db.add(en);db.flush()
        cfg=connector.Configuration(name="QA",short_description="问答",environment_id=en.id);db.add(cfg);db.commit()
        for i in range(3):
            data,error=api.create_chat(dto.ChatHistoryCreate(chat_context_id="topic",chat_query=f"问{i}",chat_answer={"text":f"答{i} 🪶"},chat_summary="摘要",configuration_id=cfg.id,environment_id=en.id,user_id=12),db)
            assert error is None,error
            assert data.primary_chat==(i==0)
            _,err=api.create_feedback(dto.FeedbackCreate(chat_context_id="topic",chat_id=data.chat_id,feedback_status=1,feedback_json={"rating":i}),db)
            assert err is None,err
    engine.dispose();engine=create_engine(uri)
    with Session(engine) as db:
        rows,err=api.list_all_chats_by_context_id("topic",db);assert err is None
        normalized=sorted((r.chat_query,r.chat_answer,r.primary_chat,r.feedback_json) for r in rows)
        assert normalized==[(f"问{i}",{"text":f"答{i} 🪶"},i==0,{"rating":i}) for i in range(3)]
    engine.dispose()
    return normalized
