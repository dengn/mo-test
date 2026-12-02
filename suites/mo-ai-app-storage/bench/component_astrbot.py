import os
from pathlib import Path
from sqlalchemy.engine import make_url
async def exercise(url,out,kind):
    """AstrBot async SharedPreferences writer and cold reader: nested bot settings, plugin namespace isolation, removal and fallback."""
    uri=make_url(url)
    os.environ['ASTRBOT_ROOT']=str(out/("bot-home-"+kind))
    from astrbot.core.db.po import Preference
    from astrbot.core.db.sqlite import SQLiteDatabase
    from astrbot.core.db.matrixone_preferences import MatrixOnePreferences
    from astrbot.core.utils.shared_preferences import SharedPreferences
    def store():
        return SQLiteDatabase(uri.database) if kind=="sqlite" else MatrixOnePreferences(url)
    db=store()
    if kind=="sqlite":
        async with db.engine.begin() as c:await c.run_sync(Preference.__table__.create)
    prefs=SharedPreferences(db,json_storage_path=str(out/("pref-"+kind+".json")))
    await prefs.put_async("plugin","one","ui",{"picks":["首选",2]})
    await prefs.put_async("plugin","two","ui",{"picks":["其他"]})
    await prefs.put_async("plugin","one","ui",{"picks":["已更新",3]})
    await prefs.put_async("plugin","one","ephemeral",{"v":3})
    await prefs.remove_async("plugin","one","ephemeral")
    await prefs.close();await db.engine.dispose()
    db=store();prefs=SharedPreferences(db,json_storage_path=str(out/("pref-"+kind+".json")))
    result=[await prefs.get_async("plugin",key,"ui") for key in ("one","two")]
    assert result==[{"picks":["已更新",3]},{"picks":["其他"]}]
    assert await prefs.get_async("plugin","one","ephemeral","absent")=="absent"
    await prefs.close();await db.engine.dispose()
    return result
