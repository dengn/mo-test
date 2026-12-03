"""Check the original archive, the published source snapshots and the campaign results."""
import argparse
import hashlib
import json
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verify(work):
    expected, name = (ROOT / 'mo-ai-50-evidence.sha256').read_text().split()
    archive = ROOT / 'mo-ai-50-evidence.tar.gz'
    if name != archive.name or digest(archive) != expected:
        raise ValueError('Evidence archive checksum mismatch')
    with tarfile.open(archive, 'r:gz') as tar:
        members = tar.getmembers()
        manifest = json.load(tar.extractfile('SHA256.json'))
        if len(members) != len(manifest) + 1 or {m.name for m in members} != set(manifest) | {'SHA256.json'}:
            raise ValueError('Unexpected or duplicate archive member')
        for member in members:
            path = Path(member.name)
            if path.is_absolute() or '..' in path.parts or not member.isfile():
                raise ValueError(f'Unexpected archive path: {path}')
        tar.extractall(work, members=members, filter='data')

    for name, expected in manifest.items():
        if digest(work / name) != expected:
            raise ValueError(f'Incorrect archived bytes: {name}')
        visible = ROOT / name
        if visible.is_file() and digest(visible) != expected:
            raise ValueError(f'Published file differs from archive: {name}')
    first_round = json.loads((ROOT.parent / 'cases.json').read_bytes())
    if json.loads((work / 'results/previous-cases.json').read_bytes()) != first_round:
        raise ValueError('First-round exclusion list differs from this checkout')

    # Keep the extracted receipts byte-identical when the audit refreshes its timestamp.
    outputs = [work / 'results' / name for name in ('audited.json', 'wide-audit.json', 'width-migrations.csv')]
    original = {path: path.read_bytes() for path in outputs}
    try:
        for script in ('audit_campaign.py', 'audit_widths.py'):
            subprocess.run([sys.executable, '-B', str(work / 'bench' / script)], cwd=work, check=True)
        audit = json.loads(outputs[0].read_bytes())
        widths = json.loads(outputs[1].read_bytes())
        if audit['verified'] != 50 or audit['audit_failures'] or widths['passed'] != widths['eligible'] or widths['pending']:
            raise ValueError('Incomplete campaign results')
    finally:
        for path, data in original.items():
            path.write_bytes(data)
    print(f"Verified {len(manifest)} files, 50 distinct projects and {widths['passed']} width migrations.")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extract', type=Path, help='keep all verified files in a new directory')
    args = parser.parse_args()
    if args.extract is None:
        with tempfile.TemporaryDirectory() as tmp:
            verify(Path(tmp))
    else:
        work = args.extract.resolve()
        work.mkdir(parents=True, exist_ok=False)
        verify(work)
