"""Independently reconstruct acknowledged business keys and failed calls from archived application journals."""
import hashlib
import json
from pathlib import Path


def audit_pair(archive, pair, *, combined=False):
    batch = Path("batch-" + pair["build"][:8])

    def member(mode, name):
        path=Path(pair[mode]["evidence"]).with_name(name)
        return str(path if combined else path.relative_to(batch))

    def record(mode, name):
        return json.loads(archive.read(member(mode, name)))

    shared = record("shared", "readback.json")
    capacity = record("capacity", "readback.json")
    pending = {}
    shared_count = writes = shared_errors = next_id = 0
    shared_sha = hashlib.sha256()
    with archive.open(member("shared", "events.jsonl")) as events:
        for line in events:
            shared_sha.update(line)
            kind, key, *rest = json.loads(line)
            if kind == "intent":
                assert key == next_id and rest[0] in {"read","write","random-read"}, (pair["project"], key, next_id, rest)
                next_id += 1
                pending[key] = rest[0]
            else:
                method = pending.pop(key)
                if kind == "ack":
                    shared_count += 1
                    writes += method == "write"
                elif kind == "error":
                    shared_errors += 1
                else:
                    raise ValueError((pair["project"], kind))
    assert not pending and next_id == shared_count+shared_errors
    assert (shared_count, writes, shared_errors) == (shared["total_acks"], shared["verified_write_acks"], shared["errors"]), (
        pair["project"], shared_count, writes, shared_errors, shared)

    capacity_count = capacity_errors = 0
    last_key = -1
    capacity_sha = hashlib.sha256()
    with archive.open(member("capacity", "writes.jsonl")) as events:
        for line in events:
            capacity_sha.update(line)
            kind, key, *_ = json.loads(line)
            assert key > last_key, (pair["project"], key, last_key)
            last_key = key
            if kind == "ack":
                capacity_count += 1
            elif kind == "error":
                capacity_errors += 1
            else:
                raise ValueError((pair["project"], kind))
    levels = record("capacity","levels.json")
    assert capacity_count == capacity["verified_write_acks"] == levels[-1]["acknowledged"]
    if "write_errors" in capacity:
        assert capacity_errors == capacity["write_errors"]
    return dict(project=pair["project"],build=pair["build"],app_commit=pair["app_commit"],
                adaptation_sha256=pair["adapter_sha256"],shared_journal=str(Path(pair["shared"]["evidence"]).with_name("events.jsonl")),
                shared_journal_sha256=shared_sha.hexdigest(),shared_requests=next_id,shared_acknowledged=shared_count,
                shared_acknowledged_writes=writes,shared_errors=shared_errors,capacity_journal=str(Path(pair["capacity"]["evidence"]).with_name("writes.jsonl")),
                capacity_journal_sha256=capacity_sha.hexdigest(),capacity_acknowledged=capacity_count,capacity_errors=capacity_errors)


def verify_archive(path):
    import zipfile
    with zipfile.ZipFile(path) as archive:
        manifest=json.loads(archive.read("manifest-sha256.json"))
        if len(archive.namelist())!=len(manifest)+1 or set(archive.namelist())!=set(manifest)|{"manifest-sha256.json"}:
            raise ValueError("archive membership differs from its manifest")
        for name,expected in manifest.items():
            with archive.open(name) as stream:
                if hashlib.file_digest(stream,"sha256").hexdigest()!=expected:
                    raise ValueError("invalid SHA-256 for "+name)
        pairs=json.loads(archive.read("results/exact-source-pressure-pairs.json"))
        expected=json.loads(archive.read("results/verified-business-journals.json"))
        order=lambda row:(row["project"].lower(),row["build"])
        actual=sorted((audit_pair(archive,pair,combined=True) for pair in pairs),key=order)
        if actual!=sorted(expected,key=order) or len({r["project"].lower() for r in actual})!=100:
            raise ValueError("business journals differ from verified results")
        return dict(verified_projects=100,verified_project_build_pairs=len(actual),verified_files=len(manifest))


if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive",type=Path)
    print(json.dumps(verify_archive(parser.parse_args().archive),indent=2))
