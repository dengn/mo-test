from sqlalchemy import select
from superagentx.db_store.db_storage import SQLBaseStorage
from superagentx.db_store.schema.models import DBTrace,DBPipe,DBAgent,DBSpan,DBMetric
async def exercise(url,out,kind):
    """Create and complete pipes, agents, traces, spans and metrics; reopen and validate relationships."""
    s=SQLBaseStorage(url);await s.setup()
    for i in range(4):
        p=f"pipe-{i}";a=f"agent-{i}";sp=f"span-{i}"
        await s.create_pipe(p,conversation_id=f"conversation-{i}",input_query="问题 "+str(i))
        await s.mark_agent_completed(p,a,"runner","工作 "+str(i),"Completed")
        await s.start_span(span_id=sp,trace_id=p,span_name="回答",span_kind="llm")
        await s.add_span_attribute(sp,"语言","中文")
        await s.add_span_event(span_id=sp,event_name="generated",event_data={"index":i})
        await s.record_metric(name="score",value=i+0.5,labels={"split":"dev"},trace_id=p,span_id=sp)
        await s.end_span(span_id=sp)
        await s.update_pipe_status(p,"Completed")
    await s.close()
    s=SQLBaseStorage(url)
    data=[]
    for i in range(4):
        p=f"pipe-{i}";a=f"agent-{i}";sp=f"span-{i}"
        assert await s.pipe_exists(p) and await s.is_agent_processed(p,a,"runner")
        async with s.session_factory() as session:
            trace=(await session.scalars(select(DBTrace).where(DBTrace.trace_id==p))).one()
            span=(await session.scalars(select(DBSpan).where(DBSpan.span_id==sp))).one()
            metric=(await session.scalars(select(DBMetric).where(DBMetric.trace_id==p))).one()
            assert span.trace_id==trace.id and trace.end_time is not None and span.end_time is not None
            assert (trace.query_input,span.status,metric.value)==("问题 "+str(i),"ok",i+0.5)
            data.append([p,trace.status,trace.query_input,span.span_name,metric.value,metric.labels])
    await s.close()
    return data
