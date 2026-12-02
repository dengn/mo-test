"""Check the actual concurrent ORM sessions used by Evidently's blocking coroutine API."""
import asyncio
import json
from pathlib import Path
import sys

from app_sweep import build_adapter,create
from component_trial import dump
from workload_metadata import snapshot


async def run(stage):
    from sqlalchemy import create_engine,event
    from uuid import UUID
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "sources/evidently/src"))
    from evidently.ui.service.storage.sql.metadata import SQLProjectMetadataStorage

    root=Path(__file__).resolve().parents[1]
    att=json.loads((root/"results/main-live-verified.json").read_text())
    assert stage.startswith("sweep_evidently_workers_"+att["sha"][:8]+"_")
    folder=root/"results"/stage;folder.mkdir()
    create(stage);snapshot("evidently",folder,"physical concurrent ORM connections using the upstream monitoring repository")
    op,cold=await build_adapter("evidently",stage,folder)
    direct=create_engine("matrixone+pymysql://root:111@127.0.0.1:16001/"+stage)
    baseline=SQLProjectMetadataStorage(direct)
    active=peak=0
    @event.listens_for(direct,"checkout")
    def checkout(connection,record,proxy):
        nonlocal active,peak
        active+=1;peak=max(peak,active)
    @event.listens_for(direct,"checkin")
    def checkin(connection,record):
        nonlocal active
        active-=1
    rows=await asyncio.gather(*(baseline.get_project(UUID(int=1)) for _ in range(8)))
    assert active==0 and peak==1 and all(row.name=="监控 -1" for row in rows)
    direct.dispose()
    ids=list(range(8))
    await asyncio.gather(*(op("write",i) for i in ids))
    await asyncio.gather(*(op.read_record(i) for i in ids))
    await cold(ids)
    counts=json.loads((folder/"evidently-orm-concurrency.json").read_text())
    assert counts["warm"]["peak_checked_out"]>=2 and counts["cold"]["peak_checked_out"]>=2
    snapshots=json.loads((folder/"monitoring-snapshot-ids.json").read_text())
    assert set(snapshots)==set(map(str,[-1,*ids])) and len(set(snapshots.values()))==9
    dump(folder/"verified.json",dict(snapshot_ids_cold_verified=len(snapshots),build=att["sha"],binary_sha256=att["binary_sha256"],clients=8,direct_coroutine_peak_connections=peak,
         worker_peak_connections=counts["warm"]["peak_checked_out"],reconnected_peak_connections=counts["cold"]["peak_checked_out"],
         acknowledged_projects=len(ids),retained_projects=len(ids),disjoint_connection_ids=True))


if __name__=="__main__":asyncio.run(run(sys.argv[1]))
