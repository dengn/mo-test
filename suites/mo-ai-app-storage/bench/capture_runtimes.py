"""Fingerprint the installed application runtimes used by this batch without changing them."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
out = root / "results/package-versions"
out.mkdir(exist_ok=True)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def store(name, data):
    path = out / name
    temp = path.with_suffix(".part")
    temp.write_text(data)
    temp.replace(path)


packages = """
from importlib.metadata import distributions
import sys
print(sys.version.replace(chr(10), ' '))
for name,version in sorted({(d.metadata['Name'],d.version) for d in distributions() if d.metadata['Name']},key=lambda pair:pair[0].lower()):
    print(f'{name}=={version}')
"""
interpreters = {}
kits = {}
for kit in sorted([root / "venv", *root.glob("*-venv")]):
    python = kit / "bin/python"
    if not python.is_file():
        continue
    key = kit.resolve()
    if key not in interpreters:
        listing = subprocess.check_output([python, "-I", "-c", packages], text=True)
        filename = "python-" + hashlib.sha256(listing.encode()).hexdigest()[:16] + ".txt"
        store(filename, listing)
        interpreters[key] = filename
    kits[kit.name] = interpreters[key]
store("environments.json", json.dumps(kits, indent=2))

binaries = {}
for project, path in {
    "katib": root / "bins/katib-workload",
    "kfp": root / "bins/kfp-workload",
    "ragflow": root / "bins/ragflow-workload",
    "openagent": root / "go-openagent/openagent-steady",
    "openfang": root / "rust-openfang/bin/openfang-steady",
    "one-api-0.6.10": root / "bins/one-api-loopback",
}.items():
    revision = subprocess.check_output(["git","-C",root/"sources"/project,"rev-parse","HEAD"], text=True).strip()
    binaries[project] = dict(path=str(path.relative_to(root)), sha256=digest(path), size=path.stat().st_size, app_commit=revision)
store("native-binaries.json", json.dumps(binaries, indent=2))
