"""Scale synchronous application processes separately from outstanding benchmark requests."""
import math
from pathlib import Path
from component_trial import dump
from resources import memory_snapshot

def configure(operation,clients,opened,folder,cold_processes,worker_mib):
    quota,period=Path("/sys/fs/cgroup/cpu.max").read_text().split()
    cores=math.ceil(int(quota)/int(period)) if quota!="max" else 8
    max_workers=max(4,min(64,cores*8))
    observed_cost=worker_mib*(1<<20)
    history=[]
    def report():
        dump(folder/"client-config.json",dict(warm_processes=len(clients),cold_processes=cold_processes,
             model="one synchronous application call per warm process",max_warm_processes=max_workers,
             worker_growth=history))
    report()
    async def prepare(width):
        nonlocal observed_cost
        target=min(max_workers,width)
        if len(clients)>=target:return
        initial=len(clients)
        reason="requested concurrency" if width<=max_workers else "synchronous client process ceiling"
        while len(clients)<target:
            ram=memory_snapshot()
            if ram["limit"]-ram["nonreclaimable_estimate"]<3*(1<<30)+observed_cost:
                reason="working memory reserve before adding a process"
                break
            client=await opened("warm-"+str(len(clients)))
            try:
                await client.request("read",-1)
            except BaseException:
                await client.close()
                raise
            clients.append(client)
            after=memory_snapshot()
            observed_cost=max(observed_cost,after["nonreclaimable_estimate"]-ram["nonreclaimable_estimate"])
        history.append(dict(requested=width,before=initial,after=len(clients),reason=reason))
        report()
    operation.prepare_width=prepare
