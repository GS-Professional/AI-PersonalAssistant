#!/usr/bin/env python3
"""Check, back up and restore a trusted owner's private memory checkout offline."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from assistant import engine

require = engine.require
SOURCE = Path(__file__).resolve().parent
CORE = {".mem-v1", "mem", "SYSTEM.md", "SOUL.md", "INDEX.md", "inbox.md"}


def local_git_only():
    # An inherited Git-hook environment could redirect init, checkout or object writes.
    redirects = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_NAMESPACE",
                 "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_SHALLOW_FILE")
    require(not any(key in os.environ for key in redirects), "Clear Git path overrides before transfer.")


def checksum(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def destination(path):
    """Never overwrite an existing file, checkout or symlink."""
    path = Path(path).expanduser().absolute()
    require(path.name not in ("", ".", "..") and path.parent.is_dir(), "Choose an existing parent directory.")
    target = path.parent.resolve() / path.name
    require(not target.is_symlink() and not target.exists(), "Destination already exists.")
    require(not any((p / ".git").exists() or (p / ".git").is_symlink() for p in target.parents),
            "Keep private copies outside Git working trees.")
    return target


def tracked(root, revision):
    """Validate the destination tree before checking out any bundle content."""
    names = set()
    for line in engine.git(root, "ls-tree", "-r", "-z", revision, raw=True).split(b"\0"):
        if not line:
            continue
        info, _, name = line.decode("utf-8").partition("\t")
        mode, kind, _ = info.split()
        require(kind == "blob" and (mode == "100644" or (name == "mem" and mode == "100755")),
                "Unexpected link, executable or nested repository in the saved tree.")
        require(name in CORE or engine.memory_path(name), "Unexpected tracked file in memory checkout.")
        names.add(name)
    require(CORE <= names, "Incomplete memory checkout.")
    return names


def inspect_checkout(root, revision):
    """Always use the trusted source engine. The archived executable stays inert."""
    require(engine.head(root) == revision, "Checkout revision changed.")
    require(not engine.git(root, "status", "--porcelain", "--untracked-files=all"), "Review uncommitted edits first.")
    names = tracked(root, revision)
    for name in names:
        require(engine.file_at(root, name).is_file(), "A tracked file is missing.")
    require(engine.git(root, "rev-parse", "--is-shallow-repository") == "false",
            "A complete backup requires the full local history.")
    memory = engine.Memory(root, "default")
    memory.check()
    require(names == set(memory.rows) | CORE, "Untracked memory or missing subject files.")
    require(not memory.oversized(), "Review mem paginate before backing up.")
    engine.git(root, "fsck", "--full", "--no-dangling")
    return {"revision": revision, "files": len(names), "records": len(memory.by_id),
            "captures": len(memory.notes()), "index_current": memory.index() == engine.read(root, "INDEX.md"),
            "engine_matches_source": checksum(root / "mem") == checksum(SOURCE / "mem"),
            "policy_matches_source": checksum(root / "SYSTEM.md") == checksum(SOURCE / "SYSTEM.md")}


def check(root):
    local_git_only()
    root = Path(root).resolve()
    with engine.locked(root, False, 10):
        return inspect_checkout(root, engine.head(root))


def unpack(bundle, target):
    """Import HEAD into an empty repository without configuring a remote."""
    require(not any(target.iterdir()), "Expected an empty temporary directory.")
    heads = engine.git(target, "bundle", "list-heads", str(bundle)).splitlines()
    require(len(heads) == 1 and re.fullmatch(r"(?:[a-f0-9]{40}|[a-f0-9]{64}) HEAD", heads[0]),
            "Expected a single HEAD from a private memory backup.")
    revision = heads[0].split()[0]
    fmt = "sha256" if len(revision) == 64 else "sha1"
    engine.git(target, "init", "-q", "--template=", "--object-format=" + fmt)
    engine.git(target, "bundle", "verify", str(bundle))
    engine.git(target, "bundle", "unbundle", str(bundle))
    require(engine.git(target, "cat-file", "-t", revision) == "commit", "The backup lacks a commit.")
    tracked(target, revision)
    engine.git(target, "update-ref", "HEAD", revision)
    engine.git(target, "read-tree", revision)
    engine.git(target, "-c", "core.autocrlf=false", "checkout-index", "--all")
    require(not engine.git(target, "remote"), "Unexpected remote in restored checkout.")
    with engine.locked(target, False, 10):
        return inspect_checkout(target, revision)


def read_bundle(file, target, expected=None):
    local_git_only()
    file = Path(file).expanduser()
    require(not file.is_symlink() and file.is_file(), "Select a regular local backup file.")
    file = file.resolve()
    digest = checksum(file)
    require(expected is None or digest == expected, "Backup checksum mismatch.")
    report = unpack(file, target)
    require(checksum(file) == digest, "Backup changed during verification.")
    return {**report, "sha256": digest}


def verify(file, expected=None):
    with tempfile.TemporaryDirectory(prefix="mem-verify-") as tmp:
        return read_bundle(file, Path(tmp), expected)


def backup(root, output, expected=None):
    local_git_only()
    root, output = Path(root).resolve(), destination(output)
    with tempfile.TemporaryDirectory(prefix=".mem-backup-", dir=output.parent) as tmp:
        bundle = Path(tmp) / "memory.bundle"
        with engine.locked(root, False, 10):
            revision = engine.head(root)
            require(expected is None or revision == expected, "Stale revision. Review the current checkout.")
            original = inspect_checkout(root, revision)
            engine.git(root, "bundle", "create", str(bundle), "HEAD")
            require(engine.head(root) == revision, "Checkout changed during backup.")
        bundle.chmod(0o600)
        report = verify(bundle)
        require(report["revision"] == revision and report["records"] == original["records"],
                "Restored copy differs from source.")
        with bundle.open("rb") as f:
            os.fsync(f.fileno())
        # The link is created only if the destination is still absent.
        os.link(bundle, output)
        engine.sync_dir(output.parent)
    return report


def restore(file, path, expected=None):
    target = destination(path)
    with tempfile.TemporaryDirectory(prefix=".mem-restore-", dir=target.parent) as tmp:
        checkout = Path(tmp) / "checkout"
        checkout.mkdir(mode=0o700)
        report = read_bundle(file, checkout, expected)
        # Exclusive creation reserves the name. Never merge with an existing directory.
        target.mkdir(mode=0o700)
        os.replace(checkout, target)
        engine.sync_dir(target.parent)
    return report


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check").add_argument("root")
    create = sub.add_parser("backup")
    create.add_argument("root")
    create.add_argument("output")
    create.add_argument("--expect", help="Require this full Git revision")
    for name in ("verify", "restore"):
        action = sub.add_parser(name)
        action.add_argument("file")
        if name == "restore":
            action.add_argument("target")
        action.add_argument("--sha256", help="Compare with a separately saved checksum")
    args = parser.parse_args()
    try:
        if args.command == "check":
            report = check(args.root)
        elif args.command == "backup":
            report = backup(args.root, args.output, args.expect)
        elif args.command == "verify":
            report = verify(args.file, args.sha256)
        else:
            report = restore(args.file, args.target, args.sha256)
        print(json.dumps({"status": "ok", "operation": args.command, **report}, indent=2))
        return 0
    except engine.Refusal as error:
        print(str(error)[:240], file=sys.stderr)
    except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired):
        print("Cannot complete the local operation. Check paths, available space and Git.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
