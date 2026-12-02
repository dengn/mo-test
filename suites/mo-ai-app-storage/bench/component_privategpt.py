import os
import sys
from datetime import UTC,datetime
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """PrivateGPT migration runner and skills repository. Verify initial and subsequent versions, tenant visibility, deletion and a reopened repository."""
    repo=Path(__file__).resolve().parents[1]/"sources/privategpt"
    sys.path.insert(0,str(repo))
    os.environ.update(PGPT_SETTINGS_FOLDER=str(repo),PGPT_HOME=str(out/"pgpt-home"))
    from private_gpt.settings.settings import settings
    from private_gpt.components.persistence.persistence_component import PersistenceComponent
    from private_gpt.components.skills.repositories.skill_repository import SQLAlchemySkillRepository, CreateSkillInput, SkillPagination
    from private_gpt.components.skills.models.skill_entities import SkillFrontmatter,SkillVersionEntity
    cfg=settings().model_copy(deep=True)
    u=make_url(url)
    cfg.database.provider=cfg.skills.database=kind
    cfg.database.local_path=str(out)
    cfg.database.database="private-skills" if kind=="sqlite" else u.database
    if kind=="matrixone":
        cfg.database.host=u.host
        cfg.database.port=u.port
        cfg.database.username=u.username
        cfg.database.password=u.password
    def connect():
        component=PersistenceComponent(cfg)
        component.apply_migrations()
        return component,SQLAlchemySkillRepository(cfg,component)
    async def close(component):
        client=component.get_client(kind)
        if kind=="matrixone":
            await client.close()
        else:
            await client._async_engine.dispose()
            client._sync_engine.dispose()
            from private_gpt.components.sqlite.sqlite_client import LazySQLiteFactory
            LazySQLiteFactory.close_instance()
    def version(key,n):
        date=datetime(2026,1,n,tzinfo=UTC)
        return SkillVersionEntity(id=f"{key}-{n}",skill_id=key,version=str(n),frontmatter=SkillFrontmatter(name="example",description=f"工具 {n}"),storage_prefix=f"{key}/{n}",created_at=date)
    component,skills=connect()
    for key,collection in [("skill-a","east"),("skill-b","west")]:
        initial=version(key,1)
        await skills.create_skill(CreateSkillInput(id=key,collection=collection,display_title=key,source="custom",loading="lazy",created_at=initial.created_at,initial_version=initial))
    assert await skills.create_version(version("skill-a",2),"east")
    assert await skills.create_version(version("skill-a",3),"west") is None
    await close(component)
    component,skills=connect()
    page=await skills.list_skills("east",SkillPagination(limit=5))
    assert [x.id for x in page.data]==["skill-a"] and not page.has_more
    assert await skills.get_skill("skill-a","west") is None
    row=await skills.get_version("skill-a","2","east")
    assert row.frontmatter.description=="工具 2"
    assert await skills.delete_skill("skill-b","west")
    assert await skills.get_skill("skill-b","west") is None
    await close(component)
    return {"ids":[x.id for x in page.data],"version":row.version,"description":row.frontmatter.description}
