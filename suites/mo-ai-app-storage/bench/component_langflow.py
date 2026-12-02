from uuid import UUID
from langflow.memory import aadd_messages,aget_messages
from langflow.schema.message import Message
from langflow.services.database.models.message.model import MessageTable
from langflow.services.database.service import DatabaseService
from lfx.services.settings.base import Settings
from lfx.services.settings.auth import AuthSettings
from lfx.services.settings.service import SettingsService
from lfx.services.manager import get_service_manager
from lfx.services.schema import ServiceType
async def exercise(url,out,kind):
    """Langflow monitor message creation and chat memory retrieval scoped to both flow and user after engine reopen."""
    import os
    os.environ["LANGFLOW_DATABASE_URL"]=url
    def open_db():
        settings=Settings(database_url=url,config_dir=str(out/"config"),alembic_log_to_stdout=True)
        service=DatabaseService(SettingsService(settings,AuthSettings()))
        assert str(service.engine.url.render_as_string(hide_password=False))==url
        get_service_manager().services[ServiceType.DATABASE_SERVICE]=service
        return service
    db=open_db()
    async with db.engine.begin() as c:await c.run_sync(MessageTable.__table__.create)
    flow=UUID(int=10)
    for u in (1,2):
        for i in range(4):
            msg=await Message.create(text=f"对话 {u}-{i} 🪶",sender="User",sender_name="guest",session_id="shared")
            await aadd_messages(msg,flow_id=flow,user_id=UUID(int=u))
    await db.engine.dispose()
    db=open_db();rows=[]
    for u in (1,2):
        messages=await aget_messages(session_id="shared",flow_id=flow,user_id=UUID(int=u),order="ASC")
        values=[m.text for m in messages]
        assert values==[f"对话 {u}-{i} 🪶" for i in range(4)],values
        rows.append(values)
    assert await aget_messages(session_id="shared",flow_id=flow,user_id=UUID(int=9))==[]
    await db.engine.dispose()
    return rows
