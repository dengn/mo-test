from sqlalchemy.ext.asyncio import create_async_engine
from langbot.pkg.agent.runner.persistent_state_store import PersistentStateStore
from langbot.pkg.entity.persistence.runner_state import RunnerState


async def exercise(url, out, kind):
    """LangBot's persistent runner state. Upsert Unicode JSON, paginate keys, reopen, verify scope isolation and delete."""
    engine = create_async_engine(url)
    async with engine.begin() as conn:
        await conn.run_sync(RunnerState.__table__.create)
    store = PersistentStateStore(engine)
    for scope in ("binding-a", "binding-b"):
        for i in range(3):
            result = await store.state_set(scope, f"memory-{i}", [scope, i], "runner", scope, "conversation")
            assert result == (True, None), result
    assert (await store.state_set("binding-a", "memory-1", {"text":"已更新 🪶"}, "runner", "binding-a", "conversation"))[0]
    await engine.dispose()
    engine = create_async_engine(url)
    store = PersistentStateStore(engine)
    assert await store.state_list("binding-a", prefix="memory-", limit=2) == (["memory-0", "memory-1"], True)
    assert await store.state_delete("binding-b","memory-0")
    assert not await store.state_delete("binding-b","memory-0")
    rows = [[await store.state_get(scope,f"memory-{i}") for i in range(3)] for scope in ("binding-a","binding-b")]
    assert rows[0][1] == {"text":"已更新 🪶"} and rows[1] == [None, ["binding-b",1], ["binding-b",2]]
    await engine.dispose()
    return rows
