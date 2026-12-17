"""Build a reproducible local distribution from a fixed list of reviewed files."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
import zipfile

VERSION = "1.0.0"
NAME = f"AI-PersonalAssistant-{VERSION}"
ROOT = Path(__file__).resolve().parent
MANIFEST = "SHA256SUMS"
FILES = tuple(sorted([
    "mem", "SYSTEM.md", "PROJECT_INSTRUCTIONS.md", "README.md", "RELEASE.md", "docs/architecture.svg",
    *(f"{name}.py" for name in (
        "pa", "release", "agent", "assistant", "calendar_export", "consolidation", "daily", "dialogue",
        "episodes", "extraction", "handoff", "mcp_server", "personal", "planning", "providers", "quality",
        "routines", "vault", "workplan")),
    *(f"docs/{name}.md" for name in (
        "assistant", "calendar", "commands", "consolidation", "continuity", "conversation", "daily", "design",
        "dialogue", "personal", "planning", "portability", "providers", "quality", "recovery", "session",
        "workflows")),
    *(f"tests/test_{name}.py" for name in (
        "agent", "assistant", "changes", "commitments", "consolidation", "daily", "dialogue", "episodes",
        "extraction", "memory", "personal", "planning", "portability", "providers", "quality", "recall",
        "recovery", "release", "routines", "scale", "vault", "workplan")),
]))


def read_file(root, name):
    path = root / name
    if path.parent.is_symlink() or path.is_symlink() or not path.is_file():
        raise ValueError(f"Missing or linked distribution file: {name}")
    return path.read_bytes()


def checksums(files):
    return "".join(f"{hashlib.sha256(data).hexdigest()}  {name}\n"
                   for name, data in sorted(files.items())).encode("utf-8")


def contents(root):
    if (root / ".mem-v1").exists():
        raise ValueError("A private memory folder cannot be packaged.")
    files = {name: read_file(root, name) for name in FILES}
    manifest = checksums(files)
    existing = root / MANIFEST
    if (existing.exists() or existing.is_symlink()) and read_file(root, MANIFEST) != manifest:
        raise ValueError("Distribution checksum mismatch. Check the original download.")
    files[MANIFEST] = manifest
    return files


def build(output, root=ROOT):
    """Never scan a user's folder or overwrite a previous build."""
    root = Path(root).resolve()
    output = Path(output).resolve(strict=True)
    if not output.is_dir() or output == root or root in output.parents:
        raise ValueError("Choose an existing destination outside the software folder.")
    if any((p / ".mem-v1").exists() or (p / ".git").exists() for p in (output, *output.parents)):
        raise ValueError("Keep distributions outside private folders and Git checkouts.")
    target = output / (NAME + ".zip")
    files = contents(root)
    with tempfile.TemporaryDirectory(dir=output) as tmp:
        archive = Path(tmp) / target.name
        # Stored entries avoid compressor version drift. Normalize order, permissions and dates.
        with zipfile.ZipFile(archive, "x", compression=zipfile.ZIP_STORED) as package:
            for name, data in sorted(files.items()):
                info = zipfile.ZipInfo(NAME + "/" + name, (1980, 1, 1, 0, 0, 0))
                info.create_system = 3
                mode = 0o755 if name == "mem" else 0o644
                info.external_attr = (stat.S_IFREG | mode) << 16
                package.writestr(info, data)
        with zipfile.ZipFile(archive) as package:
            if len(package.infolist()) != len(files) or any(
                    package.read(NAME + "/" + name) != data for name, data in files.items()):
                raise ValueError("Distribution failed verification")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        os.link(archive, target)
    return {"filename": target.name, "version": VERSION, "files": len(files), "sha256": digest}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.destination), indent=2))
        return 0
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        print(str(error), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
