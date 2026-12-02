"""Workload adapters for the application paths verified by component_trial."""
import asyncio
import json
from sqlalchemy.engine import make_url
from payload_fixture import for_record

async def build(project,name,out):
    u=f"matrixone+asyncmy://root:111@127.0.0.1:16001/{name}"
    if project=="llama":
        from llama_index.core.storage.chat_store.sql import SQLAlchemyChatStore
        from llama_index.core.base.llms.types import ChatMessage
        def new():return SQLAlchemyChatStore(table_name="message_store",async_database_uri=u)
        client=new()
        async def write(i):
            await client.add_messages(f"thread-{i}",[ChatMessage(role="user",content=f"问题 {i}"),ChatMessage(role="assistant",content=for_record(f"答复 {i} 🪶",i))])
        async def check(store,i):
            rows=await store.get_messages(f"thread-{i}")
            assert [x.content for x in rows]==[f"问题 {i}",for_record(f"答复 {i} 🪶",i)]
        async def reopen():
            await client._async_engine.dispose()
            return new()
    elif project=="basic":
        from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
        from basic_memory.models.project import Project
        from basic_memory.repository.project_repository import ProjectRepository
        from uuid import UUID
        def project_name(i):return "n-seed" if i<0 else f"n-{i}"
        def external_id(i):return str(UUID(int=i+2))
        repo=ProjectRepository()
        engine=create_async_engine(u)
        async with engine.begin() as c:await c.run_sync(Project.__table__.create)
        client=async_sessionmaker(engine,expire_on_commit=False)
        async def write(i):
            async with client.begin() as session:
                await repo.add(session,Project(name=project_name(i),external_id=external_id(i),description=for_record(f"内容 {i} 🪶",i),path=f"/notes/{i}"))
        async def check(store,i):
            async with store() as session:
                p=await repo.get_by_external_id(session,external_id(i))
                assert p.name==project_name(i) and p.permalink==project_name(i) and p.description==for_record(f"内容 {i} 🪶",i) and p.path==f"/notes/{i}"
        async def reopen():
            await engine.dispose()
            return async_sessionmaker(create_async_engine(u))
    elif project=="graph":
        from component_graph import State
        from langgraph.graph import StateGraph,START,END
        from matrixone_graph import MatrixOneSaver
        conn=make_url(u).set(drivername="mysql").render_as_string(hide_password=False)
        graph=StateGraph(State)
        graph.add_node("respond",lambda s:{"value":[f"答复 {s['value'][-1]}"]})
        graph.add_edge(START,"respond");graph.add_edge("respond",END)
        holder=MatrixOneSaver.from_conn_string(conn)
        saver=holder.__enter__();saver.setup()
        client=graph.compile(checkpointer=saver)
        def scope(i):return {"configurable":{"thread_id":f"thread-{i}"}}
        def values(i):
            prompt=for_record(f"问 {i}",i)
            return [prompt,"答复 "+prompt]
        async def write(i):
            v=await asyncio.to_thread(client.invoke,{"value":[values(i)[0]]},scope(i))
            assert v["value"]==values(i)
        async def check(store,i):
            row=await asyncio.to_thread(store.get_state,scope(i))
            assert row.values["value"]==values(i)
        async def reopen():
            nonlocal holder
            holder.__exit__(None,None,None)
            holder=MatrixOneSaver.from_conn_string(conn)
            return graph.compile(checkpointer=holder.__enter__())
    elif project=="superagi":
        import sys
        sys.path.insert(0,str(out.parents[1]/"sources/superagi"))
        from sqlalchemy import create_engine
        from sqlalchemy.orm import sessionmaker
        from superagi.models.agent_execution import AgentExecution
        from superagi.models.agent_execution_feed import AgentExecutionFeed
        uri=make_url(u).set(drivername="matrixone+pymysql")
        engine=create_engine(uri)
        for table in (AgentExecution.__table__,AgentExecutionFeed.__table__):table.create(engine)
        client=sessionmaker(engine)
        ids={}
        def feed(i):return "Tool lookup "+for_record(str(i),i)
        def put(i):
            with client() as session:
                run=AgentExecution(agent_id=7,name=f"run-{i}",status="RUNNING",current_feed_group_id="g")
                session.add(run);session.commit()
                rid=run.id
                AgentExecution.update_tokens(session,rid,17)
                session.add(AgentExecutionFeed(agent_execution_id=rid,role="system",feed=feed(i),feed_group_id="g"))
                session.commit();ids[i]=rid
        async def write(i):await asyncio.to_thread(put,i)
        def verify(store,i):
            with store() as s:
                run=AgentExecution.find_by_id(s,ids[i])
                assert run.name==f"run-{i}" and run.num_of_tokens==17 and run.num_of_calls==1
                assert AgentExecutionFeed.get_last_tool_response(s,ids[i],"lookup")==feed(i)
        async def check(store,i):await asyncio.to_thread(verify,store,i)
        async def reopen():
            engine.dispose();return sessionmaker(create_engine(uri))
    else:raise ValueError(project)
    await write(-1)
    async def op(method,i):
        if method=="write":await write(i)
        else:await check(client,-1)
    async def lookup(i):await check(client,i)
    op.read_record=lookup
    async def cold(ids):
        fresh=await reopen()
        await check(fresh,-1)
        width=1 if project=="graph" else 8
        for start in range(0,len(ids),width):
            group=ids[start:start+width]
            await asyncio.gather(*(check(fresh,i) for i in group))
            checked=start+len(group)
            if checked%256==0 or checked==len(ids):
                temp=out/"cold-progress.part"
                temp.write_text(json.dumps(dict(checked=checked,expected=len(ids))))
                temp.replace(out/"cold-progress.json")
    return op,cold
