"""Grow a retained dataset through the application's writer and reconcile every acknowledged key."""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

from app_sweep import build_adapter, create
from component_trial import dump
from load_environment import sample
from resources import resource_limit


async def grow(op, folder, journal):
    confirmed = []
    next_key = 0
    target = 32
    concurrency_limit = 8
    levels = []
    samples = []
    first_write = time.monotonic()
    sample_started = first_write
    sample_start_count = 0
    widest_seen = 0
    peak_at_width = {}
    slow_intervals = 0
    boundary = None
    while boundary is None:
        environment = sample(folder)
        started = time.monotonic()
        workers = min(2 ** min(len(levels), 3), concurrency_limit)
        attempts_by_width = {}
        error_count = 0
        while len(confirmed) < target:
            boundary = resource_limit(folder)
            if boundary:
                break
            now = time.monotonic()
            if now - first_write >= 180:
                boundary = "180 second application insertion budget across all levels"
                break
            if now - sample_started >= 15:
                rate = (len(confirmed) - sample_start_count) / (now - sample_started)
                if workers == widest_seen:
                    peak = peak_at_width.get(workers, 0)
                    slow_intervals = slow_intervals + 1 if peak and rate < peak * .5 else 0
                    peak_at_width[workers] = max(peak, rate)
                else:
                    slow_intervals = 0
                samples.append(dict(elapsed_s=now-first_write, sample_s=now-sample_started, workers=workers,
                                    acknowledged=len(confirmed), inserts_s=rate, sustained_slow_intervals=slow_intervals))
                dump(folder / "insertion-samples.json", samples)
                sample_started, sample_start_count, widest_seen = now, len(confirmed), workers
                if slow_intervals >= 3:
                    boundary = "three 15 second intervals below half the peak insertion rate at the same writer count"
                    break
            widest_seen = max(widest_seen, workers)
            count = min(workers, target - len(confirmed))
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
            batches_by_writer_count=attempts_by_width, errors=error_count,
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
    op, cold = await build_adapter(project, database, folder)
    with (folder / "writes.jsonl").open("x", buffering=1) as journal:
        confirmed, levels, boundary = await grow(op, folder, journal)
    await cold(confirmed)
    from counter_recovery import check
    check(project,folder)
    att = json.loads((root / "results/main-live-verified.json").read_text())
    dump(folder / "readback.json", dict(
        project=project, build=att["sha"], binary_sha256=att["binary_sha256"],
        verified_write_acks=len(confirmed), boundary=boundary, max_configured_writers=8,
        levels=len(levels), insertion_budget_s=180, write_errors=sum(level["errors"] for level in levels),
    ))


if __name__ == "__main__":
    asyncio.run(run(*sys.argv[1:]))
