"""Explicit, local recall of project sessions from daily logs and their Git snapshots."""
import re

import quality

BUDGET = 1000


def query(question, project):
    phrase = " ".join(question.casefold().split()).rstrip("?!.,")
    phrase = re.sub(r" (?:on|for|in) (?:the )?" + re.escape(project) + r"(?: project)?$", "", phrase)
    if phrase in ("show my sessions", "list sessions", "show recent sessions", "recent sessions"):
        return "sessions", ""
    match = re.fullmatch(
        r"(?:what did we (?:do|decide|finish|settle|work on)|what happened|recap|summarize)"
        r" (?:on |in |during )?(?:the )?(today|yesterday|last session|previous session|\d{4}-\d{2}-\d{2})", phrase)
    if match:
        return "session", "last" if match[1].endswith("session") else match[1]


def date_filter(engine, value):
    if value in ("today", "yesterday"):
        return (engine.dt.date.today() - engine.dt.timedelta(days=int(value == "yesterday"))).isoformat()
    engine.require(engine.valid_date(value), "Use today, yesterday or an ISO date")
    return value


def entries(engine, root, path, when):
    """Session logs are shared. Select by exact project reference before formatting."""
    key = when if re.fullmatch(engine.ID, when) else None
    if not key and when not in ("", "last"):
        files = [date_filter(engine, when)]
    else:
        files = sorted((p.stem for p in (root / "sessions").glob("*.md") if engine.valid_date(p.stem)),
                       reverse=True)
    for date in files:
        name = f"sessions/{date}.md"
        if not engine.file_at(root, name).exists():
            continue
        for row in reversed(engine.parse(name, engine.read(root, name))[1]):
            if not engine.active(row) or row.get("source_ref") != path:
                continue
            if key and key != row["id"]:
                continue
            yield row
            if key or when == "last":
                return


def historical_rows(engine, root, path, rev):
    if not engine.git(root, "ls-tree", "--name-only", rev, "--", path):
        return []
    return engine.parse(path, engine.git(root, "show", rev + ":" + path) + "\n")[1]


def saved_change(engine, root, path, entry, current):
    """Recover the saved version from its introducing commit, never today's text."""
    key, day = entry["id"], entry["about"]
    log = f"sessions/{day}.md"
    match = engine.git(root, "log", "--first-parent", "-1", "--format=%H %P",
                       "-S", "<!-- id: " + key, "HEAD", "--", log).split()
    if len(match) < 2:
        return None
    tip, base = match[:2]
    saved = next((r for r in historical_rows(engine, root, log, tip) if r["id"] == key), None)
    if not saved or saved.get("source_ref") != path or not engine.active(saved):
        return None
    before = {b["id"]: b for b in historical_rows(engine, root, path, base) if engine.active(b)}
    after = [b for b in historical_rows(engine, root, path, tip) if engine.active(b)]
    conflict = {r["id"] for a, b, (kind, _) in quality.issues(engine, after)
                if kind == "conflict" for r in (a, b)}

    def claim(row):
        return {k: v for k, v in row.items() if k not in ("updated", "last_read")}

    lines = []
    removed = set(before) - {r["id"] for r in after}
    for row in after:
        record = row["id"]
        if record in before and claim(row) == claim(before[record]):
            continue
        latest = current.get(record)
        if not latest or latest["source"] == "ai-suggested" or latest["status"] not in ("active", "superseded"):
            # Omit archives and stale records even if an older commit still contains them.
            continue
        flags = ["edited" if record in before else "new version" if row.get("supersedes") else "added"]
        if latest["status"] != "active":
            flags.append("now superseded")
        elif claim(row) != claim(latest):
            flags.append("later edited")
        if "low" in (row["confidence"], latest["confidence"]):
            flags.append("uncertain")
        if record in conflict:
            flags.append("possible conflict")
        if engine.task_state(row):
            if "minutes" in row:
                flags.append(row["minutes"] + " min")
            flags.extend(f"{k} {row[k]}" for k in ("priority", "due", "followup", "repeat") if k in row)
            if engine.dependencies(row):
                flags.append(f"{len(engine.dependencies(row))} prerequisites")
        text = " ".join(row["text"].split())
        lines.append((record, f"[{record}] {', '.join(flags)} · {row['title']} — {text}"))
    if removed:
        lines.append((None, f"{len(removed)} previous record(s) left the active set."))
    return lines


def lookup(engine, root, path, mode, when, page):
    """Run under a shared lock. Never give providers access to session history."""
    engine.require(isinstance(when, str), "Expected a date or session ID")
    when = when.strip().lower() or ("last" if mode == "session" else "")
    current = {}
    if mode == "session" and engine.file_at(root, path).exists():
        current = {b["id"]: b for b in engine.parse(path, engine.read(root, path))[1]}
    items = []
    for entry in entries(engine, root, path, when):
        ref = entry["id"]
        prefix = f"{entry['about']} [{ref}]"
        summary = " ".join(entry["text"].split())
        if mode == "sessions":
            items.append((ref, None, f"{prefix} {summary}"))
            continue
        lines = saved_change(engine, root, path, entry, current)
        if lines is None:
            lines = [(None, "Earlier revision unavailable. " + summary)]
        elif not lines:
            lines = [(None, "No visible project record changes. " + summary)]
        for record, text in lines:
            line = f"{prefix} {text}"
            if engine.size(line) > BUDGET - 65:
                line = f"{prefix} [{record or ref}] Inspect the original entry locally."
            items.append((ref, record, line))
    groups = engine.pages(items, lambda item: engine.size(item[2]) + 1, BUDGET - 64, 8)
    selected = engine.select_page(groups, page)
    evidence = []
    for session, record, _ in selected:
        for key, kind in ((session, "episode"), (record, "record")):
            if key and {"id": key, "kind": kind} not in evidence:
                evidence.append({"id": key, "kind": kind})
    heading = "Project sessions" if mode == "sessions" else "Historical project activity"
    lines = [heading + f" · page {page}/{len(groups)}", *(item[2] for item in selected)]
    return {"status": "found" if items else "not_stored", "mode": mode, "evidence": evidence,
            "page": page, "pages": len(groups), "omitted": len(items) - len(selected),
            "answer": "\n".join(lines) if selected else "No matching project session stored."}
