"""Inspect the published app cases and restore the sources selected for a run."""
import argparse
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def new_directory(destination):
    dest = destination.absolute()
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        tree = Path(tmp) / "tree"
        tree.mkdir()
        yield tree
        tree.rename(dest)


def sources(case, phase):
    build = "batch-" + case["matrixone_commit"][:8]
    files = read(ROOT / "history" / (build + ".json"))
    override = case["tests"][phase].get("overrides")
    if override:
        files.update(read(ROOT / override))
    return build, files


def restore(case, phase, dest):
    build, files = sources(case, phase)
    pool = read(ROOT / "history/files.json")
    with new_directory(dest) as tree:
        batch = tree / build
        for name, expected in files.items():
            base = tree if name.startswith(("matrixone-langchain/", "matrixone-sqlalchemy/")) else batch
            target = base / name
            original = ROOT / pool[expected]
            if sha256(original) != expected:
                raise ValueError(original)
            target.parent.mkdir(exist_ok=True, parents=True)
            shutil.copyfile(original, target)
            if name.endswith(".sh"):
                target.chmod(0o755)
        for kit in ("npm-chatbox", "npm-chatbox-history-payload"):
            package = batch / kit / "package.json"
            if package.exists() and sha256(package) == sha256(ROOT / kit / "package.json"):
                shutil.copyfile(ROOT / kit / "pnpm-lock.yaml", batch / kit / "pnpm-lock.yaml")
        results = batch / "results"
        results.mkdir(exist_ok=True)
        shutil.copyfile(ROOT / "results/100-project-adaptations.json", results / "100-project-adaptations.json")
        record = read(ROOT / "history/builds" / (build + ".json"))
        # Retain the historical selection for launch_main, but generate server identity on each new run.
        pin = record.get("batch-start.json", {"commit": case["matrixone_commit"], "checked_at": None})
        (results / "batch-start.json").write_text(json.dumps(pin, indent=2))
        source_patch = case["adaptation"]
        if source_patch and source_patch.startswith("patches/"):
            (results / "app-patches").mkdir()
            shutil.copy(ROOT / source_patch, results / "app-patches")
        (batch / "sources").mkdir()
        (batch / "bins").mkdir()
        # The Go and Rust trial modules compile the bench sources at these package paths.
        links = {
            "go-openagent/main.go": "openagent_case.go",
            "go-openagent/steady/main.go": "openagent_steady.go",
            "rust-openfang/src/main.rs": "openfang_case.rs",
            "rust-openfang/src/bin/openfang-steady.rs": "openfang_steady.rs",
        }
        for target, name in links.items():
            driver = batch / "bench" / name
            if driver.is_file():
                out = batch / target
                out.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(driver, out)
    print(dest.absolute() / build)


def checkout(case, dest):
    def git(tree, *args):
        return subprocess.check_output(["git", "-C", str(tree), *args])

    def fetch(tree, repo, rev):
        git(tree, "init", "-q")
        git(tree, "remote", "add", "origin", "https://github.com/" + repo + ".git")
        git(tree, "fetch", "--depth=1", "origin", rev)
        git(tree, "checkout", "--quiet", "--detach", "FETCH_HEAD")
        if git(tree, "rev-parse", "HEAD").decode().strip() != rev:
            raise ValueError("Revision mismatch for " + repo)

    with new_directory(dest) as tree:
        fetch(tree, case["project"], case["app_commit"])
        target = tree / case["patch_subdirectory"]
        if target != tree:
            module = read(ROOT / "results/mindshub-submodule.json")
            gitlink = git(tree, "ls-tree", "HEAD", case["patch_subdirectory"]).split()
            if gitlink[:2] != [b"160000", b"commit"] or gitlink[2].decode() != module["module_commit"]:
                raise ValueError("Submodule revision mismatch")
            target.mkdir(parents=True, exist_ok=True)
            fetch(target, module["module"], module["module_commit"])
        patches = [case["adaptation"], *case["dependency_patches"]]
        for patch in patches:
            if patch and patch.startswith("patches/"):
                git(target, "apply", "--whitespace=nowarn", str(ROOT / patch))
        published = ROOT / "projects" / case["project"] / "source"
        for name in case["adapted_source_files"]:
            if sha256(tree / name) != sha256(published / name):
                raise ValueError("Restored source differs from the published file: " + name)
    print(dest.absolute())


def verify(cases):
    for name, expected in read(ROOT / "checksums.json").items():
        if sha256(ROOT / name) != expected:
            raise ValueError(name)
    pool = read(ROOT / "history/files.json")
    for digest, path in pool.items():
        if sha256(ROOT / path) != digest:
            raise ValueError(path)
    adaptations = {row["project"]: row for row in read(ROOT / "results/100-project-adaptations.json")}
    if len(cases) != 100 or set(adaptations) != set(cases):
        raise ValueError("Incomplete project catalog")
    for name, case_path in cases.items():
        case = read(ROOT / case_path)
        row = adaptations[name]
        if case["app_commit"] != row["app_commit"] or case["project"] != name:
            raise ValueError(name)
        if row["artifact"] and sha256(ROOT / row["artifact"]) != row["sha256"]:
            raise ValueError(row["artifact"])
        for lock in row.get("dependency_lock_patches", []):
            if sha256(ROOT / lock["artifact"]) != lock["sha256"]:
                raise ValueError(lock["artifact"])
        for phase in ("functional", "shared", "capacity"):
            _, files = sources(case, phase)
            test = case["tests"][phase]
            if not {test["entry"], test.get("runner", test["entry"])} <= files.keys() or not set(files.values()) <= pool.keys():
                raise ValueError((name, phase))
    print(f"{len(cases)} projects verified, including their pinned patches and three test entry points.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("verify")
    cases = read(ROOT / "cases.json")
    inspect = commands.add_parser("show")
    inspect.add_argument("project", choices=cases)
    for name in ("harness", "checkout"):
        command = commands.add_parser(name)
        command.add_argument("project", choices=cases)
        if name == "harness":
            command.add_argument("phase", choices=("functional", "shared", "capacity"))
        command.add_argument("destination", type=Path)
    args = parser.parse_args()
    if args.command == "verify":
        verify(cases)
        return
    case = read(ROOT / cases[args.project])
    if args.command == "show":
        print(json.dumps(case, indent=2, ensure_ascii=False))
    elif args.command == "checkout":
        checkout(case, args.destination)
    else:
        restore(case, args.phase, args.destination)


if __name__ == "__main__":
    main()
