"""Reproduce the upstream slug collision on SQLite before admitting corrected capacity runs."""
import asyncio
from pathlib import Path
from uuid import UUID
from sqlalchemy.ext.asyncio import async_sessionmaker,create_async_engine
from sqlalchemy.exc import IntegrityError
from basic_memory.models.project import Project
from basic_memory.repository.project_repository import ProjectRepository
from basic_memory.utils import generate_permalink
from component_trial import dump

async def main():
    folder=Path(__file__).resolve().parents[1]/"results/basic-permalink-fixture"
    path=folder/"upstream-reference.sqlite"
    assert not path.exists()
    engine=create_async_engine("sqlite+aiosqlite:///"+str(path))
    async with engine.begin() as connection:await connection.run_sync(Project.__table__.create)
    sessions=async_sessionmaker(engine,expire_on_commit=False)
    repo=ProjectRepository()
    async def put(name,index):
        async with sessions.begin() as session:
            await repo.add(session,Project(name=name,external_id=str(UUID(int=index+2)),path="/test/"+str(index)))
    await put("n--1",-1)
    await put("n-0",0)
    try:await put("n-1",1)
    except IntegrityError as err:reason=str(err.orig)
    else:raise AssertionError("expected normalized permalink uniqueness constraint")
    await engine.dispose()
    assert generate_permalink("n--1")==generate_permalink("n-1")=="n-1" and "permalink" in reason.lower()
    labels=["n-seed",*[f"n-{i}" for i in range(1001)]]
    assert len({generate_permalink(name) for name in labels})==len(labels)
    dump(folder/"verified.json",dict(reference="SQLite",old_seed="n--1",conflicting_name="n-1",old_normalized_key="n-1",
         reference_error=reason,corrected_seed="n-seed",validated_distinct_normalized_names=len(labels),fixture_identifier="valid deterministic UUID"))

if __name__=="__main__":asyncio.run(main())
