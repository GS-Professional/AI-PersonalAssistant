#!/usr/bin/env python3
"""Preview and export a local iCalendar snapshot. No account connection or event delivery."""
import argparse
from datetime import date, datetime, timedelta, timezone
import hmac
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import uuid

import assistant as api
import handoff
import vault

engine = api.engine
require = engine.require


def escape(value):
    """Encode one TEXT value without allowing additional calendar properties."""
    handoff.screen(value)
    text = " ".join(value.split())
    return text.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;")


def folded(line):
    """RFC 5545 section 3.1. Continuation whitespace counts toward 75 octets."""
    data = bytearray()
    for char in line:
        encoded = char.encode("utf-8")
        if len(data) + len(encoded) > 75:
            yield bytes(data)
            data = bytearray(b" ")
        data.extend(encoded)
    yield bytes(data)


def serialize(events):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//AI Personal Assistant//Local planning//EN"]
    for event in events:
        all_day = event["all_day"]
        marker = ";VALUE=DATE" if all_day else ""
        lines.extend(["BEGIN:VEVENT", "UID:" + event["uid"], "DTSTAMP:" + stamp, "CLASS:PRIVATE",
                      "DTSTART" + marker + ":" + event["start"], "DTEND" + marker + ":" + event["end"],
                      "SUMMARY:" + escape(event["summary"]), "DESCRIPTION:" + escape(event["description"]),
                      "TRANSP:" + ("TRANSPARENT" if all_day else "OPAQUE"),
                      "STATUS:" + ("CONFIRMED" if all_day else "TENTATIVE"), "END:VEVENT"])
    lines.append("END:VCALENDAR")
    return b"".join(chunk + b"\r\n" for line in lines for chunk in folded(line))


def event(project, row, label, begin, end, *, all_day, condition=""):
    fmt = "%Y%m%d" if all_day else "%Y%m%dT%H%M%S"
    key = row["id"]
    identity = (project, engine.task_key(row), label, begin.isoformat())
    uid = str(uuid.uuid5(uuid.NAMESPACE_URL, "urn:ai-personal-assistant:" + "/".join(identity)))
    summary = f"{project} · {label} · {engine.TASK.fullmatch(row['title'])[2]}"
    escape(summary)
    return {"id": key, "project": project, "uid": uid, "summary": summary,
            "description": f"Saved record [{key}]. {condition}".strip(),
            "all_day": all_day, "start": begin.strftime(fmt), "end": end.strftime(fmt)}


def preview(root, project, context, *, extra=(), days=7, start=None, minutes=None):
    root = Path(root).resolve()
    names = api.daily.scope(engine, project, extra)
    require(type(days) is int and 1 <= days <= 366, "Use 1 to 366 days")
    require((start is None) == (minutes is None), "Provide both the start time and minute budget")
    if start is not None:
        require(isinstance(start, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", start),
                "Use HH:MM in local time")
        require(days == 7, "The calendar horizon applies to deadlines only")
    vault.local_git_only()
    with engine.locked(root, False, 10):
        require(engine.file_at(root, engine.soul(context)).exists(), "Unknown context")
        require(not engine.git(root, "status", "--porcelain"), "Review uncommitted edits before export")
        revision = engine.head(root)
        today = date.today()
        projects = {p: (api.local_rows(root, engine.subject("projects/" + p)), 0) for p in names}
    events, details = [], {}
    if start is not None:
        base = datetime.fromisoformat(today.isoformat() + "T" + start)
        blocks, records, details = api.routines.allocate(engine, projects, minutes, today.isoformat())
        for block in blocks:
            condition = ("Only after " + ", ".join(f"[{d}]" for d in block["after"]) + "."
                         if block["after"] else "Suggested work block.")
            events.append(event(block["project"], records[block["id"]], "Proposed",
                                base + timedelta(minutes=block["start"]), base + timedelta(minutes=block["end"]),
                                all_day=False, condition=condition))
    else:
        until = (today + timedelta(days=days)).isoformat()
        details = {"days": days, "excluded_for_review": 0}
        for name, (rows, _) in projects.items():
            _, items, records = api.planning.analyze(engine, rows, 0, today.isoformat())
            for item in items:
                if item["group"] == "context":
                    continue
                due, follow = item["due"], item["followup"]
                dates = {due: "Deadline", follow: "Follow-up"}
                if due and due == follow:
                    dates[due] = "Deadline and follow-up"
                for when, label in dates.items():
                    if not when or not today.isoformat() <= when < until:
                        continue
                    if item["group"] == "review":
                        details["excluded_for_review"] += 1
                        continue
                    begin = date.fromisoformat(when)
                    events.append(event(name, records[item["id"]], label, begin, begin + timedelta(days=1),
                                        all_day=True, condition="Task status at export · " + item["group"]))
        events.sort(key=lambda row: (row["start"], row["summary"], row["uid"]))
    result = {"revision": revision, "context": context, "projects": list(names), "date": today.isoformat(),
              "mode": "blocks" if start else "deadlines", "events": events, **details}
    return {**result, "digest": engine.fingerprint(result)}


def export(root, project, context, output, approval, **options):
    target = vault.destination(output)
    require(target.suffix.lower() == ".ics", "Choose a new .ics file")
    proposal = preview(root, project, context, **options)
    require(proposal["events"], "No eligible events")
    require(isinstance(approval, str) and re.fullmatch("[a-f0-9]{64}", approval) and
            hmac.compare_digest(proposal["digest"], approval), "Calendar changed. Preview again.")
    data = serialize(proposal["events"])
    root = Path(root).resolve()
    with tempfile.TemporaryDirectory(dir=target.parent) as folder:
        tmp = Path(folder) / "calendar.ics"
        with tmp.open("xb") as stream:
            tmp.chmod(0o600)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        with engine.locked(root, False, 10):
            require(engine.head(root) == proposal["revision"] and date.today().isoformat() == proposal["date"]
                    and not engine.git(root, "status", "--porcelain"), "Calendar changed. Preview again.")
            os.link(tmp, target)
            engine.sync_dir(target.parent)
    return {"status": "exported", "revision": proposal["revision"], "count": len(proposal["events"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--project", required=True)
    parser.add_argument("--include-project", action="append", default=[])
    parser.add_argument("--context", default="default")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--approval")
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("deadlines").add_argument("--days", type=int, default=7)
    blocks = sub.add_parser("blocks")
    blocks.add_argument("--start", required=True)
    blocks.add_argument("--minutes", required=True, type=int)
    args = parser.parse_args()
    scope = args.root, args.project, args.context
    options = {"extra": args.include_project, "days": getattr(args, "days", 7),
               "start": getattr(args, "start", None), "minutes": getattr(args, "minutes", None)}
    try:
        require(bool(args.output) == bool(args.approval), "Supply --output and --approval together")
        result = (export(*scope, args.output, args.approval, **options) if args.output else preview(*scope, **options))
        print(json.dumps(result, indent=2))
        return 0
    except engine.Refusal as error:
        print(str(error)[:240], file=sys.stderr)
    except (ValueError, OSError, TypeError, KeyError, subprocess.TimeoutExpired):
        print("Cannot create calendar. Check the private folder, Git and output location.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
