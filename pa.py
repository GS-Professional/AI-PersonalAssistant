#!/usr/bin/env python3
"""One entry point for the local personal assistant. Use --help for commands."""
import argparse
import contextlib
import io
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
import tempfile

# Also support python3 -I when run from a trusted extracted directory.
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))
import release

COMMANDS = {
    "mem": "mem", "chat": "agent.py", "assistant": "assistant.py", "handoff": "handoff.py",
    "mcp": "mcp_server.py", "calendar": "calendar_export.py", "vault": "vault.py",
    "package": "release.py",
}


def doctor():
    """No user memory, account configuration or model endpoints are inspected."""
    release.contents(ROOT)
    import assistant
    engine = assistant.engine
    engine.local_git_only()
    git = engine.git(ROOT, "--version")
    with tempfile.TemporaryDirectory(prefix="pa-doctor-") as temp:
        folder = Path(temp)
        engine.git(folder, "init", "-q", "--template=", "--object-format=sha1")
        original = folder / "sample"
        original.write_bytes(b"test")
        os.link(original, folder / "linked")
        with original.open("rb") as f:
            engine.fcntl.flock(f, engine.fcntl.LOCK_EX | engine.fcntl.LOCK_NB)
        engine.sync_dir(folder)
    return {"status": "ok", "version": release.VERSION,
            "distribution": "checksums verified" if (ROOT / release.MANIFEST).exists() else "source files present",
            "python": platform.python_version(), "git": git, "system": platform.system(),
            "temporary_filesystem": "locks, hard links and directory sync available"}


def demo():
    """Use only a fresh private temporary directory and fixed fictional input."""
    import assistant
    from agent import Session
    import handoff
    import vault

    engine = assistant.engine
    with tempfile.TemporaryDirectory(prefix="pa-demo-") as scratch:
        root = Path(scratch) / "fictional"
        with contextlib.redirect_stdout(io.StringIO()):
            engine.init(root)
        scope = (root, "atlas", "work")
        session = Session(*scope)

        def save_example(expected):
            # This private demo takes no user input, external files or model callbacks.
            preview = session.review()
            engine.require(preview["status"] == "preview" and len(preview["changes"]) == expected,
                           "Unexpected example preview")
            result = session.confirm(lambda review: review["changes"] == preview["changes"]
                                     and review["revision"] == preview["revision"])
            engine.require(result["status"] == "saved", "Unexpected example result")
            return result

        session.note("Our goal is offline reading.")
        session.note("We chose CSV for exports because the reader accepts it.")
        first = save_example(2)
        session.note("We switched to TSV for exports because titles contain commas.")
        changed = save_example(1)
        for line in ("/step sample 15 | Sample | Prepare example rows.",
                     "/step writer 25 sample | Exports | Write the TSV export routine.",
                     "/step tests 20 writer | Validation | Check field counts."):
            session.turn(line)
        final = save_example(3)
        file = Path(scratch) / "demo.bundle"
        copy = Path(scratch) / "restored"
        backup = vault.backup(root, file, final["revision"])
        vault.restore(file, copy, backup["sha256"])
        fresh = Session(copy, "atlas", "work")
        brief = fresh.turn("load memory")["brief"]
        history = fresh.turn("/session " + first["session"])
        plan = fresh.turn("/schedule 45")
        shared = handoff.bundle(copy, "atlas", "work", task="Exports", expected=final["revision"])
        engine.require(fresh.revision == final["revision"] and changed["records"][0] in brief["answer"]
                       and "CSV" not in brief["answer"] and first["records"][1] in history["answer"]
                       and "now superseded" in history["answer"] and "TSV" in shared and "CSV" not in shared
                       and [r["id"] for r in plan["items"]] == final["records"][:2]
                       and engine.head(copy) == final["revision"], "Example continuity check failed")
        return {"status": "ok", "version": release.VERSION, "project": "fictional Atlas",
                "brief": brief["answer"], "earlier_decision": history["answer"], "schedule": plan["answer"],
                "verified": ["approved checkpoints", "offline backup and restore", "fresh session",
                             "decision history", "task handoff", "conditional schedule"]}


def main():
    if os.name != "posix" or sys.version_info < (3, 10):
        print("Use Python 3.10 or later on a POSIX system.", file=sys.stderr)
        return 2
    if len(sys.argv) > 1 and sys.argv[1] in COMMANDS:
        # No shell parsing. Preserve the current directory, stdio and approval terminal.
        script = ROOT / COMMANDS[sys.argv[1]]
        os.execv(sys.executable, [sys.executable, "-E", "-s", str(script), *sys.argv[2:]])
    parser = argparse.ArgumentParser(description=__doc__, epilog="Use COMMAND --help for delegated tools.")
    parser.add_argument("--version", action="version", version=release.VERSION)
    parser.add_argument("command", choices=("doctor", "demo", *COMMANDS))
    parser.add_argument("--json", action="store_true", help="Emit a machine-readable demo or diagnostic report")
    args = parser.parse_args()
    import assistant
    try:
        result = doctor() if args.command == "doctor" else demo()
    except (assistant.engine.Refusal, assistant.engine.Empty, OSError, ValueError, subprocess.TimeoutExpired) as error:
        print(" ".join(str(error).splitlines())[:240], file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        for key, value in result.items():
            if isinstance(value, list):
                value = ", ".join(value)
            print(key.replace("_", " ").title() + "\n" + value + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
