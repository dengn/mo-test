import os
import sys
from pathlib import Path
from sqlalchemy.engine import make_url

async def exercise(url, out, kind):
    """Octop skill-package catalog creation, sharing, owner visibility, update, count, delete and cold search through SkillPackageRepo."""
    root = Path(__file__).resolve().parents[1]
    src = str(root / "sources/octop/src")
    if src not in sys.path:
        sys.path.insert(0, src)
    from octop.infra.db import migrate
    from octop.infra.db.pool import SqlitePool
    from octop.infra.db.repos.skill_packages import SkillPackageRepo

    uri = make_url(url)
    sqlite = None
    selection = "OCTOP_MATRIXONE_SKILL_PACKAGES_URL"
    old = os.environ.get(selection)
    try:
        if kind == "sqlite":
            os.environ.pop(selection, None)
            sqlite = SqlitePool(Path(uri.database))
            migrate._create_skill_packages_identity_table(sqlite)
            migrate._ensure_skill_copy_policy_schema(sqlite)
            migrate._ensure_skill_package_download_schema(sqlite)
            migrate._ensure_skill_package_shared_schema(sqlite)
        else:
            os.environ[selection] = uri.set(drivername="mysql+pymysql").render_as_string(hide_password=False)
        repo = SkillPackageRepo.from_pool(sqlite)
        for ident, owner, shared in (("a", "1", False), ("b", "2", True), ("c", "2", False)):
            assert repo.create(id=ident, name="pack-"+ident, created_by=owner, shared=shared).id == ident
        assert [p.id for p in repo.list_visible(1)] == ["a","b"]
        repo.update("a", name="pack-alpha", description="工具说明", allow_download=0)
        repo.update_skill_count("a", 7)
        repo.delete("c")
        if sqlite:
            sqlite.close()
            sqlite = SqlitePool(Path(uri.database))
        else:
            repo._db.close()
        repo = SkillPackageRepo.from_pool(sqlite)
        entry = repo.get_by_name("pack-alpha")
        receipt = dict(ids=[p.id for p in repo.list_all()], visible=[p.id for p in repo.list_visible(2)], description=entry.description, count=entry.skill_count, download=entry.allow_download)
        assert receipt == dict(ids=["a","b"],visible=["b"],description="工具说明",count=7,download=False)
        assert repo.get("c") is None
        repo._db.close()
        return receipt
    finally:
        if old is None: os.environ.pop(selection, None)
        else: os.environ[selection] = old
