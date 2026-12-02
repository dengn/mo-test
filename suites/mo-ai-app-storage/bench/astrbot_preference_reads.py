"""Compare AstrBot's cache hit and persisted preference lookup on identical business keys."""
import asyncio
import fcntl
import json
import os
from pathlib import Path
import sys
import time

from sqlalchemy import event
from app_sweep import create
from measurement_window import active_case
from workload_metadata import snapshot

root = Path(__file__).resolve().parents[1]
out = root / "results"
build = json.loads((out / "main-live-verified.json").read_text())
folder = out / ("sweep_astrbot_preference_reads_" + build["sha"][:8] + "_2")

async def measure():
    os.environ["ASTRBOT_ROOT"] = str(folder / "bot-home")
    sys.path.insert(0, str(root / "sources/astrbot"))
    from astrbot.core.db.matrixone_preferences import MatrixOnePreferences
    from astrbot.core.utils.shared_preferences import SharedPreferences

    uri = "matrixone+asyncmy://root:111@127.0.0.1:16001/" + folder.name
    fixtures = [{"sequence": n, "layout": "紧凑" if n % 2 else "标准"} for n in range(64)]
    writer = MatrixOnePreferences(uri)
    settings = SharedPreferences(writer, json_storage_path=str(folder / "writer.json"))
    for n, value in enumerate(fixtures):
        await settings.put_async("plugin", str(n), "layout", value)
    await settings.flush()

    db = MatrixOnePreferences(uri)
    prefs = SharedPreferences(db, json_storage_path=str(folder / "reader.json"))
    async def warm(n):
        return await settings.get_async("plugin", str(n), "layout")
    async def reopened(n):
        return await prefs.get_async("plugin", str(n), "layout")
    async def stored(n):
        row = await db.get_preference("plugin", str(n), "layout")
        return row.value["val"]

    for n, value in enumerate(fixtures):
        assert await warm(n) == await reopened(n) == await stored(n) == value
    selects = 0
    @event.listens_for(writer.engine.sync_engine, "before_cursor_execute")
    @event.listens_for(db.engine.sync_engine, "before_cursor_execute")
    def observed(connection, cursor, statement, parameters, context, many):
        nonlocal selects
        if statement.lstrip().upper().startswith("SELECT") and "preferences" in statement.lower():
            selects += 1

    levels = []
    for label, lookup in (("SharedPreferences.get_async after local put", warm),
                          ("SharedPreferences.get_async after reconnect", reopened),
                          ("PreferenceQueries.get_preference", stored)):
        for clients in (1, 8, 32, 128):
            first = selects
            start = time.monotonic()
            until = start + 2.5
            async def reader(worker):
                count = 0
                while time.monotonic() < until:
                    key = (worker + count) % len(fixtures)
                    assert await lookup(key) == fixtures[key]
                    count += 1
                    await asyncio.sleep(0)
                return count
            counts = await asyncio.gather(*(reader(i) for i in range(clients)))
            elapsed = time.monotonic() - start
            acknowledged = sum(counts)
            levels.append(dict(method=label, clients=clients, seconds=elapsed, calls=acknowledged,
                               preference_selects=selects-first, ops_s=acknowledged/elapsed))
            (folder / "levels.json").write_text(json.dumps(levels, indent=2))
            assert min(counts) > 0 and selects-first == (0 if lookup is warm else acknowledged), levels[-1]
    await settings.close()
    await writer.engine.dispose()
    await prefs.close()
    await db.engine.dispose()
    result = dict(build=build["sha"], binary_sha256=build["binary_sha256"], cold_verified_keys=len(fixtures),
                  unique_keys_per_dataset=len(fixtures), levels=levels, sql_observation="SQLAlchemy before_cursor_execute, SELECT against preferences")
    (folder / "verified.json").write_text(json.dumps(result, indent=2))
    print([(r["method"],r["clients"],round(r["ops_s"],1)) for r in levels], flush=True)

if __name__ == "__main__":
    folder.mkdir()
    with (out / ".measurement-window.lock").open("a") as gate:
        while True:
            fcntl.flock(gate, fcntl.LOCK_EX)
            if (root.parent / "current-batch").resolve() != root:
                sys.exit(75)
            if not active_case(out):
                break
            fcntl.flock(gate, fcntl.LOCK_UN)
            time.sleep(0.4)
        create(folder.name)
        snapshot("astrbot", folder, "application preference cache and SQL-backed persisted reads")
        asyncio.run(measure())
