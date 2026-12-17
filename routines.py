"""Local project briefings and dependency-aware projections of saved work."""
from collections import Counter, defaultdict
from heapq import heappop, heappush
import re

import planning
import quality


def query(text, project):
    line = " ".join(text.lower().split()).rstrip(".!?")
    line = re.sub(r" (?:on|for|in) (?:the )?" + re.escape(project) + r"(?: project)?$", "", line)
    if line in ("brief me", "give me a project briefing", "project briefing", "morning briefing",
                "give me a standup", "prepare my standup", "what's my project brief"):
        return "brief", ""
    m = re.fullmatch(r"(?:plan (?:my |the )?(?:next )?|i have |schedule )([0-9]{1,4}) "
                     r"(?:minutes?|min)(?:,? what (?:can|should) i (?:do|work on))?", line)
    if m:
        return "schedule", m[1]


def present(engine, mode, title, items, records, page, **metadata):
    groups = engine.pages(items, lambda i: engine.size(i["line"]) + 1,
                          planning.BUDGET - engine.size(title) - 64, 8)
    selected = engine.select_page(groups, page)
    lines = [title, *(i["line"] for i in selected)]
    if len(groups) > 1:
        lines.append(f"Page {page}/{len(groups)} · use --page N.")
    refs = dict.fromkeys(k for i in selected for k in i["refs"])
    evidence = [{k: records[ref][k] for k in ("id", "source", "updated", "confidence")} for ref in refs]
    return {"mode": mode, "page": page, "pages": len(groups), "answer": "\n".join(lines),
            "items": selected, "evidence": evidence, "omitted": len(items) - len(selected), **metadata}


def brief(engine, project, rows, questions, page, today):
    """Combine current state, recommended action, blockers and recent decisions without reading logs."""
    rows = [r for r in rows if engine.active(r)]
    records = {r["id"]: r for r in rows}
    counts, tasks, _ = planning.analyze(engine, rows, questions, today)
    conflicts = {r["id"] for a, b, (kind, _) in quality.issues(engine, rows)
                 if kind == "conflict" for r in (a, b)}
    by_id = {t["id"]: t for t in tasks if t["group"] != "context"}
    items, seen = [], set()

    def add(row, label):
        key = row["id"]
        if key in seen:
            return
        seen.add(key)
        marks = []
        if key in conflicts:
            marks.append("possible conflict")
        if row["confidence"] == "low":
            marks.append("uncertain")
        if quality.aging(engine, row):
            marks.append("check freshness")
        task = by_id.get(key)
        refs = [key]
        if task:
            marks.append(task["group"])
            if task["minutes"]:
                marks.append(f"{task['minutes']} min")
            if task["effective_due"]:
                direct = task["due"] == task["effective_due"]
                marks.append(("due " if direct else "needed by ") + task["effective_due"])
            if task["followup"]:
                marks.append("follow up " + task["followup"])
            if label == "Suggested next":
                marks.append(task["effective_priority"] + " effective priority")
                if task["downstream"]:
                    marks.append(f"{task['downstream']} downstream")
        headline = " · ".join([label, *marks, row["updated"], f"[{key}]"])
        text = " ".join(row["text"].split())
        detail = f"{task['title']} — {planning.description(row, task['title'])}" if task else text
        if row["kind"] == "decision":
            detail = row["title"] + " — " + detail
        line = headline + "\n  " + " ".join(detail.split())
        items.append({"id": key, "label": label, "line": line, "refs": refs})

    newest = sorted(reversed(rows), key=lambda r: r["updated"], reverse=True)
    for title in ("Goal", "Progress", "Blocker", "Next action"):
        for row in newest:
            if row["title"] == title:
                add(row, title)
    ready = next((t for t in tasks if t["group"] == "ready"), None)
    if ready:
        add(records[ready["id"]], "Suggested next")
    for task in tasks:
        if task["group"] in ("blocked", "review"):
            add(records[task["id"]], "Check")
    for task in sorted(by_id.values(), key=lambda t: min(t["due"] or "z", t["followup"] or "z")):
        if min(task["due"] or "z", task["followup"] or "z") <= today:
            add(records[task["id"]], "Due or overdue")
    for row in newest:
        if row["kind"] == "decision":
            add(row, "Decision")
        elif engine.task_state(row) == "done":
            add(row, "Completed")
    heading = (f"{project} · {today} · {counts['ready']} ready, {counts['waiting']} waiting, "
               f"{counts['blocked']} blocked, {counts['review']} to verify, {counts['scheduled']} scheduled, "
               f"{counts['done']} done, {questions} unresolved.")
    if not ready:
        heading += " No ready task recorded."
    if not items and rows:
        heading += " Search for other saved facts."
    return present(engine, "brief", heading, items, records, page, counts=counts,
                   status="found" if items or questions else "not_stored", date=today)


def allocate(engine, projects, minutes, today):
    """Build the full proposal before paging. No inferred durations or completion events."""
    engine.require(type(minutes) is int and 1 <= minutes <= 1440, "Choose 1 to 1440 minutes")
    pending, records, outgoing, needs = {}, {}, defaultdict(list), {}
    skipped = Counter()
    for name, (rows, questions) in projects.items():
        _, items, cited = planning.analyze(engine, rows, questions, today)
        records.update(cited)
        tasks, _ = engine.task_graph(rows)
        open_keys = {engine.task_key(cited[t["id"]]) for t in items if t["group"] != "context"}
        for item in items:
            group, key = item["group"], item["id"]
            if group == "context":
                continue
            if group not in ("ready", "waiting"):
                skipped[group] += 1
                continue
            deps = [tasks[d]["id"] for d in engine.dependencies(cited[key]) if d in open_keys]
            pending[key] = {**item, "project": name, "after": deps}
            needs[key] = len(deps)
            for d in deps:
                outgoing[d].append(key)

    queue = []

    def release(key):
        entry = pending[key]
        due = entry["effective_due"]
        rank = (*planning.urgency(due, today), engine.PRIORITIES.index(entry["effective_priority"]),
                due or "z", -entry["downstream"], engine.PRIORITIES.index(entry["priority"]),
                entry["updated"], entry["project"], engine.norm(entry["title"]), key)
        heappush(queue, rank)

    for key in pending:
        if not needs[key]:
            release(key)
    blocks, used = [], 0
    while queue:
        key = heappop(queue)[-1]
        entry = pending.pop(key)
        length = entry["minutes"]
        if not length:
            skipped["unestimated"] += 1
            continue
        if used + length > minutes:
            skipped["too_long"] += 1
            continue
        deps = entry["after"]
        condition = "only after " + ", ".join(f"[{d}]" for d in deps) if deps else "ready"
        deadline = entry["effective_due"]
        if deadline:
            condition += " · " + ("due " if deadline == entry["due"] else "needed by ") + deadline
        title = entry["title"]
        line = f"+{used}–{used+length} min · {entry['project']} · {title} [{key}]\n  {condition}"
        blocks.append({"id": key, "project": entry["project"], "title": title, "line": line,
                       "start": used, "end": used + length, "minutes": length, "after": deps,
                       "refs": [key, *deps]})
        used += length
        for child in outgoing[key]:
            needs[child] -= 1
            if not needs[child]:
                release(child)
    skipped["waiting"] += len(pending)
    return blocks, records, {"used": used, "remaining": minutes - used, "budget": minutes,
                             "deferred": dict(skipped), "total": len(blocks)}


def schedule(engine, projects, value, page, today):
    engine.require(isinstance(value, str) and re.fullmatch(r"[0-9]{1,4}", value), "Use /schedule MINUTES")
    items, records, stats = allocate(engine, projects, int(value), today)
    noun = "task" if len(items) == 1 else "tasks"
    heading = (f"Proposed sequence · {stats['used']}/{stats['budget']} min · {len(items)} {noun}. "
               "Recheck each prerequisite before starting.")
    labels = {"unestimated": "without estimates", "too_long": "over budget", "review": "to verify",
              "waiting": "waiting", "blocked": "blocked", "scheduled": "scheduled later"}
    reasons = [f"{n} {labels[k]}" for k, n in sorted(stats["deferred"].items()) if n]
    if reasons:
        heading += "\nDeferred · " + ", ".join(reasons) + "."
    if not items:
        heading += " No estimated work fits."
    return present(engine, "schedule", heading, items, records, page, date=today,
                   status="found" if items or reasons else "not_stored", **stats)


def task_selection(engine, rows, target):
    """Primary task, direct dependencies and a small number of lexical leads."""
    query = engine.norm(engine.clean(target, maximum=100))
    tasks, _ = engine.task_graph(rows)
    matches = [r for r in tasks.values() if (r["id"] == query if re.fullmatch(engine.ID, query)
               else engine.norm(engine.TASK.fullmatch(r["title"])[2]) == query)]
    engine.require(len(matches) == 1, "Use one exact current task title or ID from this project")
    task = matches[0]
    labels = {task["id"]: "selected task"}
    unavailable = 0
    for key in engine.dependencies(task):
        if key in tasks:
            labels[tasks[key]["id"]] = "direct prerequisite"
        else:
            unavailable += 1
    if unavailable:
        labels[task["id"]] += f" · {unavailable} unavailable prerequisites"
    generic = {"build", "check", "work", "prepare", "update", "implement", "review", "test", "write"}
    title = quality.keywords(engine.TASK.fullmatch(task["title"])[2]) - generic
    terms = (title | quality.keywords(task["text"])) - generic
    candidates = []
    for row in rows:
        if engine.task_state(row) or row["kind"] not in ("decision", "fact"):
            continue
        shared = terms & quality.keywords(row["title"] + " " + row["text"])
        if len(shared) < 2 and not any(len(t) >= 5 for t in shared & title):
            continue
        score = (len(shared & title), len(shared), row["kind"] == "decision", row["updated"], row["id"])
        candidates.append((score, row["id"]))
    for _, key in sorted(candidates, reverse=True)[:4]:
        labels[key] = "possible relevance by keyword"
    return labels
