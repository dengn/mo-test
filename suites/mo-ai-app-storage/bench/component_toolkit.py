import os,random,sys
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """Agent Service Toolkit command-agent run and history retrieval through its configured short-term checkpoint store across reconnects."""
    root=Path(__file__).resolve().parents[1]
    sys.path.insert(0,str(root/"sources/agent-service-toolkit/src"))
    os.environ["USE_FAKE_MODEL"]="true"
    os.environ["LANGCHAIN_TRACING_V2"]="false"
    from core.settings import settings,DatabaseType
    from pydantic import SecretStr
    from memory import initialize_database
    import importlib.util
    # The registry imports optional agents that initialize remote search connectors.
    # Load the same compiled command agent directly for its checkpoint contract.
    spec=importlib.util.spec_from_file_location("command_agent",root/"sources/agent-service-toolkit/src/agents/command_agent.py")
    module=importlib.util.module_from_spec(spec)
    sys.modules["command_agent"]=module
    spec.loader.exec_module(module)
    command_agent=module.command_agent
    from langchain_core.messages import HumanMessage
    uri=make_url(url)
    settings.SQLITE_DB_PATH=uri.database
    settings.DATABASE_TYPE=DatabaseType.SQLITE if kind=="sqlite" else DatabaseType.MATRIXONE
    settings.MATRIXONE_URL=SecretStr(uri.set(drivername="mysql").render_as_string(hide_password=False))
    evidence=[]
    configs=[{"configurable":{"thread_id":f"agent-{i}"}} for i in range(2)]
    async with initialize_database() as saver:
        await saver.setup()
        command_agent.checkpointer=saver
        for i,c in enumerate(configs):
            random.seed(125+i)
            state=await command_agent.ainvoke({"messages":[HumanMessage(content=f"任务 {i}")]},c)
            messages=[m.content for m in state["messages"]]
            assert len(messages)==3 and messages[1] in ("Hello a","Hello b")
            evidence.append(messages)
    async with initialize_database() as saver:
        command_agent.checkpointer=saver
        for i,c in enumerate(configs):
            data=await command_agent.aget_state(c)
            messages=[m.content for m in data.values["messages"]]
            assert messages==evidence[i] and messages[0]==f"任务 {i}"
        assert not (await command_agent.aget_state({"configurable":{"thread_id":"unused"}})).values
    return evidence
