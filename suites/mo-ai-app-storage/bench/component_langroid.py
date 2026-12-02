from sqlalchemy import create_engine,text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from langroid.agent.special.sql.sql_chat_agent import SQLChatAgent,SQLChatAgentConfig
from langroid.agent.special.sql.utils.tools import RunQueryTool
async def exercise(url,out,kind):
    """Langroid SQLChatAgent business query tool over seeded AI evaluation results with cold aggregate reads."""
    uri=make_url(url).set(drivername="sqlite" if kind=="sqlite" else "matrixone+pymysql")
    eng=create_engine(uri)
    with eng.begin() as conn:
        conn.execute(text("CREATE TABLE evaluations (id INTEGER PRIMARY KEY, model VARCHAR(24) NOT NULL, score INTEGER NOT NULL)"))
        conn.execute(text("INSERT INTO evaluations (id,model,score) VALUES (:i,:m,:s)"),[dict(i=i,m="model-"+str(i%3),s=i*2) for i in range(15)])
    eng.dispose()
    answers=[]
    for repeat in range(2):
        eng=create_engine(uri)
        with Session(eng) as s:
            agent=SQLChatAgent(SQLChatAgentConfig(database_session=s,llm=None,use_helper=False))
            for group in range(3):
                q=f"SELECT SUM(score) AS total_score FROM evaluations WHERE model='model-{group}'"
                raw=agent.run_query(RunQueryTool(query=q))
                expected=sum(i*2 for i in range(group,15,3))
                block=raw.split("==== result ====")[1].split("================")[0].strip()
                import re
                token=re.fullmatch(r"\((?:Decimal\('(\d+)'\)|(\d+)),\)",block)
                assert token and int(token.group(1) or token.group(2))==expected,block
                answers.append(expected)
                with (out/(kind+"-display.txt")).open("a") as raw_log:raw_log.write(block+"\n")
        eng.dispose()
    assert answers[:3]==answers[3:]
    return answers
