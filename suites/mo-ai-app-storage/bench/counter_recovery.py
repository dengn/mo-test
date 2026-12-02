"""Reconcile the complete stored rate-limit counters against the application request journal."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import re
import sys

import pymysql
from component_trial import dump

QUERIES = {
    "documentai": ("item", "SELECT subject, count FROM rate_limit_counter"),
    "claudemem": ("record-", "SELECT subject_id, hits FROM rate_limit_counters"),
}

def check(project, folder):
    if project not in QUERIES:
        return
    if not re.fullmatch(r"sweep_(capacity_)?" + project + r"_[0-9a-f]{8}(_r[0-9]+)?", folder.name):
        raise ValueError(folder.name)
    prefix, query = QUERIES[project]
    clients = folder / "client-config.json"
    pools = json.loads(clients.read_text()) if clients.exists() else {"warm_processes": 1, "cold_processes": 1}
    # One warm seed write, a hit for every extra warm process, and one hit per cold process.
    expected = Counter({-1: pools["warm_processes"] + pools["cold_processes"]})
    unknown = Counter()
    intents = {}
    shared = (folder / "events.jsonl").is_file()
    path = folder / ("events.jsonl" if shared else "writes.jsonl")
    with path.open() as journal:
        for line in journal:
            action, operation, *details = json.loads(line)
            if action == "intent":
                method = details[0]
                key = operation if method == "write" else details[1] if len(details) > 1 else -1
                intents[operation] = (method, key)
                continue
            method, key = intents.pop(operation) if shared else ("write", operation)
            if action == "ack":
                # The business-level cold reader also calls hit() once per acknowledged new key.
                expected[key] += 2 if method == "write" else 1
            elif action == "error":
                unknown[key] += 1
            else:
                raise ValueError(action)
    if intents:
        raise ValueError("The journal still has unfinished intents")
    expected = {prefix + str(key): n for key, n in expected.items()}
    unknown = {prefix + str(key): n for key, n in unknown.items()}
    with pymysql.connect(host="127.0.0.1", port=16001, user="root", password="111", database=folder.name) as db, db.cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()
    actual = {k: int(n) for k, n in rows}
    differences = []
    for key in sorted(actual.keys() | expected.keys() | unknown.keys()):
        low = expected.get(key, 0)
        high = low + unknown.get(key, 0)
        observed = actual.get(key, 0)
        if not low <= observed <= high:
            differences.append(dict(key=key, minimum=low, maximum=high, observed=observed))
    def digest(counters):
        return hashlib.sha256(json.dumps(sorted(counters.items()), separators=(",", ":")).encode()).hexdigest()
    result = dict(project=project, database=folder.name, rows=len(rows), expected_keys=len(expected),
                  acknowledged_increments=sum(expected.values()), observed_increments=sum(actual.values()),
                  hot_key_expected=expected[prefix+"-1"], hot_key_observed=actual.get(prefix+"-1"),
                  uncertain_increments_after_errors=sum(unknown.values()),
                  duplicate_subjects=len(rows)-len(actual), mismatched_keys=len(differences),
                  expected_sha256=digest(expected), observed_sha256=digest(actual),
                  examples=differences[:8])
    result["exact_match"] = actual == expected and len(actual) == len(rows)
    dump(folder / "counter-reconciliation.json", result)
    if differences or result["duplicate_subjects"]:
        raise ValueError("Stored rate limiter counts disagree with the application request journal")

if __name__ == "__main__":
    check(sys.argv[1], Path(__file__).resolve().parents[1] / "results" / sys.argv[2])
