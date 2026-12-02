import os
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Normal app migrations, project instructions, user isolation, update and deletion through project services."""
    os.environ["ACF_DATA_DIR"]=str(out/"private")
    from acf import config,db,projects
    config.settings.db_url=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql").render_as_string(hide_password=False)
    db.init_db()
    with db.session_scope() as session:
        u=db.User(email="test@example.invalid",name="A",password_hash="fixture")
        session.add(u);session.flush()
        uid=u.id
        p=projects.create(session,uid,{"name":"研究","instructions":"用中文回答"})
        session.flush();pid=p.id
        projects.update(p,{"instructions":"加入引用 🪶"})
    db.init_db()
    with db.session_scope() as session:
        p=projects.own(session,uid,pid)
        assert p.name=="研究" and p.instructions=="加入引用 🪶"
        try:projects.own(session,uid+2,pid)
        except ValueError:pass
        else:raise AssertionError("cross-user project returned")
        data=[p.name,p.instructions]
        projects.delete(session,p)
    with db.session_scope() as session:
        assert session.get(db.Project,pid) is None
    return data
