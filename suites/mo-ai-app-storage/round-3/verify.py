"""Check the published application sources, original receipts and earlier repository IDs."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parent
ARCHIVE = "mo-ai-200-round3-evidence.tar.gz"


def read(path):
    return json.loads(path.read_bytes())


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_previous_rounds(work):
    suite = ROOT.parent
    first = read(suite / "cases.json")
    first_ids = read(suite / "round-2/results/previous-repository-ids.json")
    second = read(suite / "round-2/results/audited.json")["cases"]
    if len(first) != 100 or first.keys() != first_ids.keys() or len(second) != 50:
        raise ValueError("Unexpected first or second round index")
    previous = {str(row["id"]): row["canonical"] for row in first_ids.values()}
    previous.update({str(row["github_id"]): row["repository"] for row in second})
    if len(previous) != 150 or previous != read(work / "results/prior-150.json"):
        raise ValueError("Third-round exclusion list differs from the merged suites")


def check_snapshots(work, manifest):
    for name, expected in manifest.items():
        original = work / name
        if digest(original) != expected:
            raise ValueError(f"Archive checksum mismatch for {name}")
        visible = ROOT / name
        if visible.is_file() and digest(visible) != expected:
            raise ValueError(f"Published file differs from archive for {name}")

    for case in read(work / "results/audited.json")["cases"]:
        run = Path(case["evidence"])
        key = run.parts[1]
        for original in (work / run / "source").rglob("*"):
            if original.is_file() and not (ROOT / original.relative_to(work)).is_file():
                raise ValueError(f"Missing published source for {key}: {original.name}")
        identity = Path("results/identities") / key
        for name in read(work / identity / "verified.json")["licenses"]:
            if digest(ROOT / "licenses" / key / name) != manifest[(identity / name).as_posix()]:
                raise ValueError(f"Published license differs from archive for {key}")


def verify(work):
    checksum = ROOT / "mo-ai-200-round3-evidence.sha256"
    expected, name = checksum.read_text().split()
    if name != ARCHIVE or digest(ROOT / ARCHIVE) != expected:
        raise ValueError("Unexpected evidence archive or checksum")
    with tarfile.open(ROOT / ARCHIVE, "r:gz") as tar:
        members = tar.getmembers()
        manifest = json.load(tar.extractfile("SHA256.json"))
        if len(members) != len(manifest) + 1 or set(tar.getnames()) != set(manifest) | {"SHA256.json"}:
            raise ValueError("Missing, unexpected or duplicate archive member")
        for member in members:
            path = Path(member.name)
            if not member.isfile() or path.is_absolute() or ".." in path.parts:
                raise ValueError(f"Unexpected archive path: {path}")
        tar.extractall(work, filter="data")
    check_snapshots(work, manifest)
    check_previous_rounds(work)

    results = work / "results"
    outputs = ["audited.json", "wide-audit.json", "width-migrations.csv", "size-audit.json"]
    originals = {name: (results / name).read_bytes() for name in outputs}
    try:
        for script in ("audit_campaign.py", "audit_widths.py", "audit_size.py"):
            subprocess.run([sys.executable, "-B", str(work / "bench" / script)], cwd=work, check=True)
        audit = read(results / "audited.json")
        if audit["verified"] != 50 or audit["audit_failures"]:
            raise ValueError("Incomplete primary audit")
        original = json.loads(originals["audited.json"])
        for field in ("cases", "engine", "verified", "audit_failures"):
            if audit[field] != original[field]:
                raise ValueError(f"Primary audit differs from archive for {field}")
        for name in outputs[1:]:
            if (results / name).read_bytes() != originals[name]:
                raise ValueError(f"Recomputed evidence differs for {name}")
        mixed = read(results / "size-audit.json")
        wide = read(results / "wide-audit.json")
        if mixed["passed"] != 50 or wide["passed"] != wide["eligible"] or wide["pending"]:
            raise ValueError("Incomplete payload checks")
    finally:
        for name, original in originals.items():
            (results / name).write_bytes(original)
    print(f"Verified {len(manifest):,} files and 50 additional repositories.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract", type=Path, help="keep the verified archive in a new directory")
    args = parser.parse_args()
    if args.extract:
        target = args.extract.resolve()
        target.mkdir(parents=True, exist_ok=False)
        verify(target)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            verify(Path(tmp))
