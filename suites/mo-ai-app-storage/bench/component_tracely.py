from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from tracely.infrastructure.db import repositories as repo
from tracely.infrastructure.db.models import Organization,Project,AssistantChat,User
async def exercise(url,out,kind):
    """Tracely in-app assistant transcript create/edit, per-user lookups, deletion and fresh project configuration."""
    uri=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql")
    eng=create_engine(uri)
    for model in (User,Organization,Project,AssistantChat):model.__table__.create(eng)
    with Session(eng) as s:
        s.add(Project(id="proj",name="实验",slug="demo"));s.commit()
        assert repo.project_assistant_model_set(s,"proj","local-eval")
        assert repo.project_rolling_summary_config_set(s,"proj",{"frequency":3})=={"frequency":3}
        ids=[]
        for i in range(4):
            messages=[{"role":"user","content":f"用户 {i} 🪶"}]
            c=repo.assistant_chat_save(s,"proj",f"u{i}",chat_id=None,messages=messages,title=f"title {i}")
            ids.append(c.id)
            messages=messages+[{"role":"assistant","content":f"答 {i}"}]
            repo.assistant_chat_save(s,"proj",f"u{i}",chat_id=c.id,messages=messages,title=f"title {i}")
    eng.dispose();eng=create_engine(uri)
    results=[]
    with Session(eng) as s:
        assert repo.project_assistant_model_get(s,"proj")=="local-eval"
        assert repo.project_rolling_summary_config_get(s,"proj")=={"frequency":3}
        for i,id_ in enumerate(ids):
            c=repo.assistant_chat_get(s,"proj",f"u{i}",id_)
            assert c.messages==[{"role":"user","content":f"用户 {i} 🪶"},{"role":"assistant","content":f"答 {i}"}]
            assert repo.assistant_chat_get(s,"proj",f"u{i+1}",id_) is None
            assert len(repo.assistant_chat_list(s,"proj",f"u{i}"))==1
            results.append([c.title,c.messages])
            assert repo.assistant_chat_delete(s,"proj",f"u{i}",id_)
            assert repo.assistant_chat_list(s,"proj",f"u{i}")==[]
    eng.dispose()
    return results
