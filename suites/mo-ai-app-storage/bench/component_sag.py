from sqlalchemy.ext.asyncio import async_sessionmaker,create_async_engine
from sag_api.services import settings_service as api
from sag_api.db.models import Setting
async def exercise(url,out,kind):
    """Model config persistence, field merges, settings and a fresh-engine startup reload."""
    engine=create_async_engine(url)
    async with engine.begin() as c:await c.run_sync(Setting.__table__.create)
    sessions=async_sessionmaker(engine,expire_on_commit=False)
    async with sessions() as s:
        await api.save_model_config(s,{"llm_model":"test-model","llm_temperature":0.25})
        await api.save_model_config(s,{"llm_temperature":0.75})
        await api.save_system_preferences(s,{"timezone":"Asia/Shanghai"})
    await engine.dispose()
    engine=create_async_engine(url)
    sessions=async_sessionmaker(engine,expire_on_commit=False)
    await api.apply_startup_overrides(sessions)
    async with sessions() as s:
        data=await api.load_overrides(s)
    assert data["llm_model"]=="test-model" and data["llm_temperature"]==0.75
    pref=api.effective_system_preferences()
    assert pref["timezone"]=="Asia/Shanghai"
    await engine.dispose()
    return {"saved":data,"timezone":pref["timezone"]}
