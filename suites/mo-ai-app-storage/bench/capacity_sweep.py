"""Grow a retained dataset through the application's writer and reconcile every acknowledged key."""
import asyncio
import concurrent.futures
import json
import os
import re
import sys
import time
from pathlib import Path

from app_sweep import build_adapter, create
from component_trial import dump
from load_environment import sample
from resources import resource_limit


def capacity_plan(folder):
    workload=json.loads((folder/"workload.json").read_text())
    stem=re.sub(r"_r\d+$","",folder.name.replace("sweep_capacity_","sweep_",1))
    plan=dict(initial_seconds=180,maximum_seconds=600,configured_writers=8)
    for shared in sorted(folder.parent.glob(stem+"*"),key=lambda p:p.stat().st_mtime,reverse=True):
        if not re.fullmatch(re.escape(stem)+r"(?:_r\d+)?",shared.name):continue
        proof=shared/"readback.json"
        phases=shared/"phases.json"
        recorded=shared/"workload.json"
        if not (proof.is_file() and phases.is_file() and recorded.is_file()):continue
        source=json.loads(recorded.read_text())
        if any(source.get(k)!=workload.get(k) for k in ("tested_app_commit","adaptation_sha256")):continue
        rows=[r for r in json.loads(phases.read_text()) if r["profile"]=="write" and r["ack"] and not r["errors"]]
        if rows:
            peak=max(r["ops_s"] for r in rows)
            near_peak=[r["clients"] for r in rows if r["ops_s"]>=peak*.9]
            plan.update(configured_writers=min(128,max(near_peak)),shared_write_peak_ops_s=peak,
                        shared_evidence=shared.name+"/phases.json")
            break
    dump(folder/"capacity-plan.json",plan)
    return plan


async def grow(op, folder, journal, plan):
    confirmed = []
    next_key = 0
    target = 32
    concurrency_limit = plan["configured_writers"]
    levels = []
    samples = []
    first_write = time.monotonic()
    sample_started = first_write
    sample_start_count = 0
    sampling_width = 1
    peak_at_width = {}
    slow_intervals = 0
    boundary = None
    deadline = plan["initial_seconds"]
    extension_target = None
    starting_disk_free = None
    lowest_disk_free = None
    extension_recovery_floor = None
    while boundary is None:
        workers = min(2 ** min(len(levels), 7), concurrency_limit)
        if hasattr(op,"prepare_width"):
            allocation_started=time.monotonic()
            await op.prepare_width(workers)
            allocation_seconds=time.monotonic()-allocation_started
            first_write+=allocation_seconds
            sample_started+=allocation_seconds
        environment = sample(folder)
        free = environment["disk_free_bytes"]
        if starting_disk_free is None:
            starting_disk_free = free
            lowest_disk_free = free
        lowest_disk_free = min(lowest_disk_free, free)
        started = time.monotonic()
        attempts_by_width = {}
        error_count = 0
        first_error = None
        while len(confirmed) < target:
            boundary = resource_limit(folder)
            if boundary:
                break
            now = time.monotonic()
            disk = os.statvfs(folder)
            free = disk.f_bavail * disk.f_frsize
            lowest_disk_free = min(lowest_disk_free, free)
            if extension_recovery_floor is not None and free < extension_recovery_floor:
                boundary = "extended capacity measurement reached its recorded disk allowance for cold verification"
                break
            if extension_target is not None and len(confirmed)>=extension_target:
                boundary = "doubled the 180-second retained volume in the extended capacity measurement"
                break
            if now-first_write>=deadline:
                env=sample(folder)
                ram=env["memory"]
                observed_growth = starting_disk_free - lowest_disk_free
                # Budget another comparable volume and retain room for its journals and cold reads.
                growth_allowance = max(256 << 20, observed_growth)
                recovery_floor = (2 << 30) + growth_allowance
                needed_disk = recovery_floor + growth_allowance
                can_extend=(extension_target is None and len(confirmed)>0 and env["disk_free_bytes"]>=needed_disk
                            and ram["limit"]-ram["nonreclaimable_estimate"]>=3*(1<<30))
                memory_available=ram["limit"]-ram["nonreclaimable_estimate"]
                reasons=[]
                if not confirmed:reasons.append("no acknowledged writes")
                if env["disk_free_bytes"]<needed_disk:reasons.append("remaining disk below the projected growth and recovery allowance")
                if memory_available<3*(1<<30):reasons.append("working memory headroom below 3 GiB")
                decision=dict(at=env["at"],acknowledged=len(confirmed),elapsed_s=now-first_write,free_disk_bytes=env["disk_free_bytes"],
                    estimated_free_working_memory_bytes=memory_available,minimum_extension_disk_bytes=needed_disk,
                    initial_disk_free_bytes=starting_disk_free,observed_disk_growth_bytes=observed_growth,
                    growth_allowance_bytes=growth_allowance,recovery_disk_floor_bytes=recovery_floor,
                    default_spill_ceiling_estimate_bytes=env["default_spill_ceiling_estimate_bytes"],
                    minimum_extension_memory_bytes=3*(1<<30),allowed=can_extend,
                    reason="extended observation time reached" if extension_target is not None else ", ".join(reasons) or "headroom available")
                plan.setdefault("decisions",[]).append(decision)
                dump(folder/"capacity-plan.json",plan)
                if can_extend:
                    extension_target=2*len(confirmed)
                    extension_recovery_floor=recovery_floor
                    deadline=plan["maximum_seconds"]
                    plan.update(initial_acknowledged=len(confirmed),extended_target=extension_target)
                    dump(folder/"capacity-plan.json",plan)
                else:
                    boundary=(f"{deadline} second application insertion budget across all levels" if extension_target is not None
                              else "180 second capacity measurement: "+", ".join(reasons))
                    break
            if workers!=sampling_width:
                sampling_width=workers
                sample_started,sample_start_count=now,len(confirmed)
                slow_intervals=0
            if now - sample_started >= 15:
                rate = (len(confirmed) - sample_start_count) / (now - sample_started)
                peak = peak_at_width.get(workers, 0)
                slow_intervals = slow_intervals + 1 if peak and rate < peak * .5 else 0
                peak_at_width[workers] = max(peak, rate)
                samples.append(dict(elapsed_s=now-first_write, sample_s=now-sample_started, workers=workers,
                                    acknowledged=len(confirmed), inserts_s=rate, sustained_slow_intervals=slow_intervals))
                dump(folder / "insertion-samples.json", samples)
                sample_started, sample_start_count = now, len(confirmed)
                if slow_intervals >= 3:
                    boundary = "three 15 second intervals below half the peak insertion rate at the same writer count"
                    break
            count = min(workers, target - len(confirmed))
            if extension_target is not None:
                count=min(count,extension_target-len(confirmed))
            keys = range(next_key, next_key + count)
            next_key += count
            attempts_by_width[count] = attempts_by_width.get(count, 0) + 1
            results = await asyncio.gather(*(op("write", key) for key in keys), return_exceptions=True)
            failed = False
            for key, result in zip(keys, results):
                if isinstance(result, BaseException):
                    if not isinstance(result, Exception):
                        raise result
                    failed = True
                    error_count += 1
                    if first_error is None:first_error=repr(result)
                    journal.write(json.dumps(["error", key, repr(result)]) + "\n")
                else:
                    confirmed.append(key)
                    journal.write(json.dumps(["ack", key]) + "\n")
            if failed:
                if count == 1:
                    boundary = "application or database error with one writer"
                    break
                concurrency_limit = min(concurrency_limit, max(1, count // 2))
                workers = concurrency_limit
        levels.append(dict(
            environment_before=environment, environment_after=sample(folder), target=target,
            acknowledged=len(confirmed), elapsed_s=time.monotonic() - started, boundary=boundary,
            batches_by_writer_count=attempts_by_width, errors=error_count,first_error=first_error,
        ))
        dump(folder / "levels.json", levels)
        os.fsync(journal.fileno())
        target *= 2
    return confirmed, levels, boundary


async def run(project, database):
    root = Path(__file__).resolve().parents[1]
    folder = root / "results" / database
    folder.mkdir()
    from workload_metadata import snapshot
    snapshot(project, folder, "capacity")
    create(database)
    plan=capacity_plan(folder)
    asyncio.get_running_loop().set_default_executor(concurrent.futures.ThreadPoolExecutor(max(32,plan["configured_writers"])))
    op, cold = await build_adapter(project, database, folder)
    with (folder / "writes.jsonl").open("x", buffering=1) as journal:
        confirmed, levels, boundary = await grow(op, folder, journal, plan)
    await cold(confirmed)
    from counter_recovery import check
    check(project,folder)
    att = json.loads((root / "results/main-live-verified.json").read_text())
    dump(folder / "readback.json", dict(
        project=project, build=att["sha"], binary_sha256=att["binary_sha256"],
        verified_write_acks=len(confirmed), boundary=boundary, max_configured_writers=plan["configured_writers"],
        levels=len(levels), insertion_budget_s=plan["maximum_seconds"] if "extended_target" in plan else plan["initial_seconds"],
        write_errors=sum(level["errors"] for level in levels),
    ))


if __name__ == "__main__":
    asyncio.run(run(*sys.argv[1:]))
