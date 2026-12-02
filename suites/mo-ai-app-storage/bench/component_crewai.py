import os
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """CrewAI persisted Flow. Run a two-step workflow, reopen the database and resume the same flow from its earlier state."""
    os.environ["XDG_DATA_HOME"]=str(out/"crewai-data")
    os.environ["XDG_CONFIG_HOME"]=str(out/"crewai-config")
    os.environ["XDG_CACHE_HOME"]=str(out/"crewai-cache")
    os.environ["CREWAI_DISABLE_TELEMETRY"]="true"
    os.environ["OTEL_SDK_DISABLED"]="true"
    from pydantic import BaseModel
    from crewai.flow.flow import Flow,start,listen
    from crewai.flow.persistence import persist
    from crewai.flow.persistence.sqlite import SQLiteFlowPersistence
    from crewai.flow.persistence.matrixone import MatrixOneFlowPersistence
    uri=make_url(url)
    def store():
        if kind=="sqlite":return SQLiteFlowPersistence(uri.database)
        return MatrixOneFlowPersistence(uri.set(drivername="matrixone+pymysql").render_as_string(hide_password=False))
    class State(BaseModel):
        count:int=0
        message:str=""
    def make(saver):
        @persist(persistence=saver)
        class Pipeline(Flow[State]):
            @start()
            def produce(self):
                self.state.count+=1
                self.state.message=f"推理 {self.state.count}"
            @listen(produce)
            def record(self):
                return self.state.message
        return Pipeline(persistence=saver)
    s=store();flow=make(s)
    assert await flow.kickoff_async()=="推理 1"
    uid=flow.state.id
    expected=s.load_state(uid)
    assert expected["count"]==1
    if kind=="matrixone":s._engine.dispose()
    s=store();flow=make(s)
    assert await flow.kickoff_async(inputs={"id":uid})=="推理 2"
    saved=s.load_state(uid)
    assert saved["message"]=="推理 2" and saved["count"]==2
    if kind=="matrixone":s._engine.dispose()
    return [expected["message"],saved["message"]]
