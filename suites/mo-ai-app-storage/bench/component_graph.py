import operator
from typing import Annotated,TypedDict
from sqlalchemy.engine import make_url
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.sqlite import SqliteSaver
from matrixone_graph import MatrixOneSaver

class State(TypedDict):
    value: Annotated[list[str],operator.add]

async def exercise(url,out,kind):
    """Compiled state graph with two nodes, independent threads, checkpoint history and cold continuation."""
    uri=make_url(url)
    def saver():return SqliteSaver.from_conn_string(uri.database) if kind=="sqlite" else MatrixOneSaver.from_conn_string(uri.set(drivername="mysql").render_as_string(hide_password=False))
    workflow=StateGraph(State)
    workflow.add_node("answer",lambda s:{"value":["答"+s["value"][-1]]})
    workflow.add_node("finish",lambda s:{"value":["完成"]})
    workflow.add_edge(START,"answer");workflow.add_edge("answer","finish");workflow.add_edge("finish",END)
    configs=[{"configurable":{"thread_id":"thread-"+str(i)}} for i in range(2)]
    expected={}
    with saver() as store:
        store.setup()
        graph=workflow.compile(checkpointer=store)
        for i,c in enumerate(configs):
            value="问"+str(i)
            run=graph.invoke({"value":[value]},c)
            expected[str(i)]=[value,"答"+value,"完成"]
            assert run["value"]==expected[str(i)]
    with saver() as store:
        graph=workflow.compile(checkpointer=store)
        for i,c in enumerate(configs):
            assert graph.get_state(c).values["value"]==expected[str(i)]
            expected[str(i)]+=["再问","答再问","完成"]
            assert graph.invoke({"value":["再问"]},c)["value"]==expected[str(i)]
        histories=[[s.values for s in graph.get_state_history(c)] for c in configs]
        assert all(len(h)>=8 for h in histories)
    return dict(expected=expected,histories=histories)
