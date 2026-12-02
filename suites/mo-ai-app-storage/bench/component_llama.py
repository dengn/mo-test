from llama_index.core.base.llms.types import ChatMessage
from llama_index.core.storage.chat_store.base_db import MessageStatus
from llama_index.core.storage.chat_store.sql import SQLAlchemyChatStore

async def exercise(url,out,kind):
    """SQLAlchemyChatStore batch append, order, offset, archive, replace, deletion, isolation and fresh-engine reads."""
    def create():return SQLAlchemyChatStore(table_name="chat_messages",async_database_uri=url)
    def messages(i): return [ChatMessage(role=r,content=f"{r} 对话 {i} 🪶",additional_kwargs={"i":i}) for r in ("user","assistant")]
    def texts(items):return [(x.role.value,x.content,x.additional_kwargs) for x in items]
    s=create()
    history=sum([messages(i) for i in range(8)],[])
    await s.add_messages("session/α",history)
    await s.add_message("other",messages(100)[0])
    assert await s.count_messages("session/α")==16
    assert texts(await s.get_messages("session/α",limit=4,offset=3))==texts(history[3:7])
    assert texts(await s.archive_oldest_messages("session/α",3))==texts(history[:3])
    assert texts(await s.get_messages("session/α",status=MessageStatus.ARCHIVED))==texts(history[:3])
    assert texts(await s.delete_oldest_messages("session/α",2))==texts(history[3:5])
    await s.set_messages("other",messages(99))
    await s._async_engine.dispose()
    cold=create()
    active=texts(await cold.get_messages("session/α"))
    archived=texts(await cold.get_messages("session/α",status=MessageStatus.ARCHIVED))
    other=texts(await cold.get_messages("other"))
    assert active==texts(history[5:]) and archived==texts(history[:3]) and other==texts(messages(99))
    await cold.delete_messages("other")
    keys=sorted(await cold.get_keys())
    assert keys==["session/α"]
    await cold._async_engine.dispose()
    return dict(active=active,archived=archived,other_before_deletion=other,keys=keys)
