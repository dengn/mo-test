"""Exercise Archon's session IDs through its native SQLite and MatrixOne session repositories."""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pymysql
from app_sweep import create
from component_trial import dump
from payload_fixture import material
from workload_metadata import snapshot

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT.parent / "sources/archon"
NEW = ROOT / "sources/archon-session-width"


def session_type(database):
    with pymysql.connect(host="127.0.0.1", port=16001, user="root", password="111",
                         database=database) as db, db.cursor() as cur:
        cur.execute("SHOW COLUMNS FROM remote_agent_workflow_node_sessions")
        return next(row[1].lower() for row in cur if row[0] == "provider_session_id")


def main(stage):
    out = ROOT / "results"
    att = json.loads((out / "main-live-verified.json").read_text())
    assert stage.startswith("sweep_archon_session_" + att["sha"][:8] + "_")
    folder = out / stage
    folder.mkdir()
    snapshot("archon", folder, "provider session IDs, reference SQLite and original/fresh/upgraded MatrixOne tables")
    with (out / ".measurement-window.lock").open("a") as lock, tempfile.TemporaryDirectory(prefix="archon-session-") as tmp:
        fcntl.flock(lock, fcntl.LOCK_EX)
        files = Path(tmp)
        for size in (65535, 65536, 1048576):
            (files / str(size)).write_text(material(size))
        for label, source in (("old", OLD), ("new", NEW)):
            kit = files / label
            kit.mkdir()
            (kit / "node_modules").symlink_to((source / "node_modules").resolve())
            shutil.copyfile(ROOT / "bench/archon-session-width.ts", kit / "case.ts")

        def run(backend, source, database, mode, variant):
            label = "-".join([backend, mode, variant])
            receipt = folder / (label + ".json")
            kit = files / source
            env = dict(os.environ, ARCHON_HOME=str(files / (backend+"-home")), DO_NOT_TRACK="1",
                       ARCHON_TELEMETRY_DISABLED="true", BUN_CONFIG_NO_INSTALL="1")
            env.pop("DATABASE_URL", None)
            env.pop("ARCHON_NODE_SESSIONS_MATRIXONE_URL", None)
            if backend == "matrixone":
                env["ARCHON_NODE_SESSIONS_MATRIXONE_URL"] = "mysql://root:111@127.0.0.1:16001/" + database
            with (folder / (label + ".log")).open("xb") as log:
                subprocess.run([ROOT / "npm-claudemem/node_modules/.bin/bun", kit / "case.ts", mode, variant,
                                files, receipt], cwd=OLD if source=="old" else NEW, env=env,
                               stdout=log, stderr=subprocess.STDOUT, check=True, timeout=120)
            return json.loads(receipt.read_text())

        previous = stage + "_legacy"
        create(previous)
        create(stage)
        run("sqlite", "old", stage, "write", "reference")
        reference = run("sqlite", "old", stage, "read", "reference")
        run("matrixone", "old", previous, "write", "legacy")
        before = run("matrixone", "old", previous, "read", "legacy")
        assert session_type(previous) == "text" and before == {"65535": reference["65535"]}
        assert run("matrixone", "new", previous, "read", "inherited") == before
        assert session_type(previous) == "longtext"
        for database, label in ((previous, "upgraded"), (stage, "fresh")):
            run("matrixone", "new", database, "write", label)
            assert run("matrixone", "new", database, "read", label) == reference
            assert session_type(database) == "longtext"

    change = out / "archon-session-width"
    dump(folder / "verified.json", dict(project="archon", build=att["sha"], binary_sha256=att["binary_sha256"],
          reference="native Archon SQLite session repository", matched=reference, old_last_accepted_bytes=65535,
          baseline_rejected_bytes=[65536,1048576], fresh_and_upgraded_verified_bytes=1048576,
          baseline_patch=hashlib.sha256((change/"baseline.patch").read_bytes()).hexdigest(),
          candidate_patch=hashlib.sha256((change/"candidate.patch").read_bytes()).hexdigest()))


if __name__ == "__main__":
    main(sys.argv[1])
