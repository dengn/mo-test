import json,os,sys
from pathlib import Path
from langchain_core.messages import AIMessage,HumanMessage
from langchain_neo4j import Neo4jGraph
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root/"sources/llmgraphbuilder/backend"))
from src.chat_history import create_neo4j_chat_message_history,clear_chat_history,get_chat_history,get_user_session_id

graph=Neo4jGraph(url=os.environ["BENCH_NEO4J"],username="neo4j",password="local-only",refresh_schema=False) if "BENCH_NEO4J" in os.environ else None
scope="bolt://fixture-graph"
def history(email):return create_neo4j_chat_message_history(graph,get_user_session_id(email,scope),email,scope)
try:
    if sys.argv[1]=="warm":
        h=history(" ALICE@example.invalid ")
        for i in range(10):h.add_message((HumanMessage if i%2==0 else AIMessage)(content=f"消息 {i} 🪶"))
        history("bob@example.invalid").add_user_message("单独会话")
        history("discard@example.invalid").add_user_message("删除")
        assert clear_chat_history(graph,"discard@example.invalid",scope)["message"]=="The chat history has been cleared."
    else:
        users=["alice@example.invalid","bob@example.invalid","discard@example.invalid"]
        result=[get_chat_history(graph,user,scope)["messages"] for user in users]
        assert result==[[{"role":"human" if i%2==0 else "ai","content":f"消息 {i} 🪶"} for i in range(3,10)],[{"role":"human","content":"单独会话"}],[]],result
        Path(os.environ["GRAPH_RECEIPT"]).write_text(json.dumps(result,ensure_ascii=False))
finally:
    if graph is not None:graph.close()
