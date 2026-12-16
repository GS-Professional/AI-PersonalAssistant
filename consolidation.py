"""Local-only filing of explicitly selected, user-authored inbox lines."""
from itertools import combinations

import extraction
import personal
import quality

SUMMARY = "Reviewed selected inbox captures."


def hidden(engine, text):
    return any(rule.search(text) for rule in
               (engine.SECRET, extraction.SENSITIVE, extraction.WITHDRAW))


def inbox(engine, root, page):
    """The shared inbox is opt-in. Never show question bodies in this view."""
    notes = engine.inbox_notes(engine.read(root, "inbox.md"))
    pages = max(1, (len(notes) + 3) // 4)
    engine.require(type(page) is int and 1 <= page <= pages, "Unknown inbox page")
    start = 4 * (page - 1)
    items = []
    for i, line in enumerate(notes[start:start + 4], start + 1):
        body = line.partition(" — ")[2].strip()
        if body.startswith("?"):
            body = "[pending question]"
        elif hidden(engine, body):
            body = "[withheld]"
        elif engine.size(body) > 360:
            body = "[long capture, inspect locally]"
        items.append({"line": i, "text": body})
    lines = [f"Shared inbox · {len(notes)} captures · page {page}/{pages}"]
    lines.extend(f"{item['line']}. {item['text']}" for item in items)
    if page < pages:
        lines.append(f"More captures available with /inbox {page + 1}.")
    return {"mode": "inbox", "status": "found" if items else "empty", "items": items,
            "page": page, "pages": pages, "answer": "\n".join(lines), "evidence": []}


def classify(engine, project, context, text, candidate):
    """Return a proposed destination and block, or a reason to leave the line alone."""
    if hidden(engine, text):
        return None, "withheld"
    if text.startswith("?") or text.endswith("?") or extraction.TENTATIVE.search(text) or extraction.NEGATED.search(text):
        return None, "unresolved"
    if engine.size(text) > 360 or len(text.split()) > 54:
        return None, "split_required"
    edit = personal.remembered(engine, text)
    if edit:
        group, kind = personal.CATEGORIES[edit["op"]]
        path = engine.soul(context) if group == "core" else engine.subject(group + "/" + edit["about"])
        return path, {"group": group, "kind": kind, "about": edit["about"], "title": edit["title"],
                      "text": edit["text"], "source": "user", "confidence": "high"}
    notes, skipped = extraction.collect(engine, project, context, {
        "project": project, "context": context, "turns": [{"role": "user", "text": text}]})
    events = extraction.extract(engine, notes, None, skipped)
    if not events:
        return None, skipped[0]["reason"] if skipped else "empty"
    # A request to remember arbitrary text alone does not establish its project.
    if events[0]["type"] == "question" or extraction.REQUEST.match(text):
        return None, "needs_routing"
    item = candidate(events[0])
    if not item:
        return None, "unclassified"
    item.pop("source_ref", None)  # This is a capture, not a conversation turn.
    return engine.subject("projects/" + project), {"group": "projects", "about": project, **item}


def plan(engine, memory, project, payload, candidate, topic):
    fields = ("revision", "project", "context", "inbox")
    engine.options(payload, fields, fields)
    notes, selection = memory.notes(), payload["inbox"]
    engine.require(isinstance(selection, list) and 1 <= len(selection) <= 24
                   and all(type(i) is int and 1 <= i <= len(notes) for i in selection)
                   and len(set(selection)) == len(selection), "Select 1 to 24 distinct inbox lines")
    proposed, held, duplicates = {}, {}, {}
    for i in sorted(selection):
        text = notes[i-1].partition(" — ")[2].strip()
        try:
            path, item = classify(engine, project, memory.context, text, candidate)
        except engine.Refusal:
            path, item = None, "needs_review"
        if path:
            proposed[i] = path, item
        else:
            held[i] = item

    def collision(a, b):
        return (topic(a["title"]) == topic(b["title"]) or engine.norm(a["text"]) == engine.norm(b["text"])
                or quality.compare(engine, a, b))

    # Compare the whole selection before accepting any row. A different input
    # order must never decide which of two conflicting claims wins.
    for i, j in combinations(proposed, 2):
        path, left = proposed[i]
        other, right = proposed[j]
        if path != other:
            continue
        if left == right:
            duplicates.setdefault(j, {"same_as_line": i})
        elif collision(left, right):
            held[i] = held[j] = "selection_conflict"

    actions, report = [], []
    for i in sorted(selection):
        if i not in held:
            path, item = proposed[i]
            for row in memory.rows.get(path, []):
                if row["status"] not in ("active", "stale"):
                    continue
                if (engine.active(row) and item["kind"] == row["kind"]
                        and item["text"] == row["text"] and topic(item["title"]) == topic(row["title"])):
                    duplicates[i] = {"id": row["id"]}
                elif collision(item, row):
                    held[i] = "check_existing"
        if i in held:
            report.append({"line": i, "action": "skip", "reason": held[i]})
        elif i in duplicates:
            actions.append({"line": i, "op": "drop"})
            report.append({"line": i, "action": "consume_duplicate", "file": path,
                           "text": item["text"], **duplicates[i]})
        else:
            actions.append({"line": i, "op": "add", **item})
            report.append({"line": i, "action": "add", "file": path, "after": item})
    batch = {"actions": actions, "summary": SUMMARY, "revision": payload["revision"],
             "context": memory.context, "read": []}
    if any(action.get("group") == "projects" for action in actions):
        batch["project"] = project
    return batch, report, []
