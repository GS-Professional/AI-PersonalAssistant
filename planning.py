"""Deterministic project planning from a single saved snapshot. No I/O or model calls."""
from collections import Counter
import re

BUDGET = 2000
REVIEW_DAYS = 30


def description(row, title):
    """Strip repeated labels while preserving the user-supplied action."""
    text = re.sub(r"^(?:Open|Blocked|Done) · ", "", row["text"])
    label = r"^(?:task|blocked|done)[: ]+" + re.escape(title) + r"(?:\s+[-—]\s+|: )"
    return re.sub(label, "", text, flags=re.I) or text


def analyze(engine, rows, questions, today=None):
    """Compute the full dependency graph before applying any display limits."""
    today = today or engine.dt.date.today().isoformat()
    tasks, order = engine.task_graph(rows)
    priorities = engine.PRIORITIES
    priority = {k: priorities.index(t.get("priority", "normal")) for k, t in tasks.items()}
    state = {k: engine.task_state(t) for k, t in tasks.items()}
    titles = {k: engine.TASK.fullmatch(t["title"])[2] for k, t in tasks.items()}
    occurrences = Counter(engine.norm(t) for t in titles.values())
    ambiguous = {k for k, title in titles.items() if occurrences[engine.norm(title)] > 1}
    uncertain = {k for k, t in tasks.items() if t["confidence"] == "low"} | ambiguous
    finished = {k for k in tasks if state[k] == "done" and k not in uncertain}
    remaining = {k: [d for d in engine.dependencies(t) if d not in finished]
                 for k, t in tasks.items() if k not in finished}
    groups, downstream = {}, {k: set() for k in remaining}
    for key, deps in remaining.items():
        if key in uncertain or any(d not in tasks or d in uncertain for d in deps):
            groups[key] = "review"
        elif state[key] == "blocked":
            groups[key] = "blocked"
        elif "repeat" in tasks[key] and tasks[key]["due"] > today:
            groups[key] = "scheduled"
        elif deps:
            groups[key] = "waiting"
        else:
            groups[key] = "ready"

    # Push priority only through open work. A manual block needs independent resolution.
    for key in reversed(order):
        if groups.get(key) == "waiting":
            for dep in remaining[key]:
                downstream[dep].add(key)
                downstream[dep].update(downstream[key])
    effective = {k: min([priority[k]] + [priority[d] for d in downstream[k]]) for k in remaining}
    due_source = {k: min((d for d in {k} | downstream[k] if "due" in tasks[d]),
                         key=lambda d: (tasks[d]["due"], d != k, d), default=None)
                  for k in remaining}
    deadlines = {k: tasks[d]["due"] if d else None for k, d in due_source.items()}
    buckets = ("ready", "review", "blocked", "waiting", "scheduled")

    def rank(k):
        return (buckets.index(groups[k]), *urgency(deadlines[k], today), effective[k], deadlines[k] or "z",
                -len(downstream[k]), priority[k],
                tasks[k]["updated"], engine.norm(tasks[k]["title"]), k)

    counts = {g: sum(s == g for s in groups.values()) for g in buckets}
    counts.update(done=len(finished), questions=questions)
    items = []
    cited = {t["id"]: t for t in tasks.values()}

    def add(row, group, line, refs=(), **details):
        items.append({"id": row["id"], "group": group, "line": line,
                      "refs": list(dict.fromkeys([row["id"], *refs])), **details})

    for key in sorted(remaining, key=rank):
        row = tasks[key]
        title = titles[key]
        group = groups[key]
        deps = engine.dependencies(row)
        refs = [tasks[d]["id"] for d in deps if d in tasks]
        reasons = [priorities[priority[key]] + " priority"]
        if "minutes" in row:
            reasons.append(row["minutes"] + " min")
        if row.get("due"):
            reasons.append(f"due {row['due']}")
        if "repeat" in row:
            reasons.append(f"repeats {row['repeat']}")
        if "followup" in row:
            reasons.append(f"follow up {row['followup']}")
        if due_source[key] and due_source[key] != key:
            deadline_id = tasks[due_source[key]]["id"]
            refs.append(deadline_id)
            reasons.append(f"needed for [{deadline_id}] due {deadlines[key]}")
        if effective[key] < priority[key]:
            cause = min(downstream[key], key=lambda k: (priority[k], tasks[k]["id"]))
            cause_id = tasks[cause]["id"]
            refs.append(cause_id)
            reasons.append(f"needed for {titles[cause]} [{cause_id}] ({priorities[effective[key]]} priority)")
        if downstream[key]:
            n = len(downstream[key])
            reasons.append("1 task depends on it" if n == 1 else f"{n} tasks depend on it")
        if key in ambiguous:
            reasons.append("conflicting task records")
        elif key in uncertain:
            reasons.append("uncertain state")
        if state[key] == "blocked":
            reasons.append("explicitly blocked")
        for d in deps:
            if d not in tasks:
                reasons.append("unavailable prerequisite")
            else:
                label = "verify" if d in uncertain else ("done" if d in finished else "needs")
                reasons.append(f"{label} [{tasks[d]['id']}]")
        if engine.age(row["updated"]) >= REVIEW_DAYS:
            reasons.append(f"last updated {row['updated']}")
        label = group.capitalize()
        line = f"{label} · {title} [{row['id']}] — {description(row, title)}\n  " + ", ".join(reasons)
        add(row, group, line, refs, priority=priorities[priority[key]], due=row.get("due"),
            repeat=row.get("repeat"), followup=row.get("followup"),
            minutes=int(row["minutes"]) if "minutes" in row else None,
            effective_due=deadlines[key], updated=row["updated"], title=title,
            effective_priority=priorities[effective[key]], downstream=len(downstream[key]))

    # Preserve explicit next actions and general blockers without guessing task links.
    for title in ("Next action", "Blocker"):
        for row in rows:
            if engine.active(row) and row["title"] == title:
                cited[row["id"]] = row
                prefix = "Uncertain · " if row["confidence"] == "low" else ""
                add(row, "context", f"{prefix}Recorded {title.lower()} · {row['text']} [{row['id']}]")

    return counts, items, cited


def urgency(deadline, today):
    return (0, deadline) if deadline and deadline <= today else (1, "")


def recommend(engine, rows, mode, page, questions):
    """Rank actionable tasks and explain dependencies with current evidence IDs."""
    counts, items, cited = analyze(engine, rows, questions)
    if items and items[0]["group"] == "ready":
        items[0]["line"] = items[0]["line"].replace("Ready ·", "Suggested next ·", 1)
    summary = (f"{counts['ready']} ready, {counts['waiting']} waiting, {counts['blocked']} blocked, "
               f"{counts['review']} to verify, {counts['scheduled']} scheduled, {counts['done']} done.")
    if questions:
        summary += f" {questions} unresolved. See /questions."
    if not counts["ready"]:
        summary += " No ready task recorded."
    pages = [[]]
    used = 0
    limit = BUDGET - engine.size(summary) - 90
    for item in items:
        cost = engine.size(item["line"]) + 1
        engine.require(cost <= limit, "Task exceeds plan display budget")
        if used + cost > limit or len(pages[-1]) >= 8:
            pages.append([])
            used = 0
        pages[-1].append(item)
        used += cost
    engine.require(type(page) is int and 1 <= page <= len(pages) and (mode == "plan" or page == 1),
                   "Unknown plan page")
    selected = pages[page - 1] if mode == "plan" else [i for i in items if i["group"] != "scheduled"][:1]
    lines = [summary] + [item["line"] for item in selected]
    if mode == "next" and len(items) > len(selected):
        lines.append("See /plan for the full list.")
    if mode == "plan" and page < len(pages):
        lines.append(f"Continue with /plan {page + 1}.")
    evidence = [{k: cited[ref][k] for k in ("id", "source", "confidence", "updated")}
                for ref in dict.fromkeys(ref for item in selected for ref in item["refs"])]
    return {"status": "found" if items or counts["done"] or questions else "not_stored",
            "counts": counts, "items": selected, "page": page, "pages": len(pages),
            "answer": "\n".join(lines), "evidence": evidence, "omitted": len(items) - len(selected)}


def trace(engine, rows, target, mode):
    """Read one current task and trace its saved edges in the requested direction."""
    tasks, _ = engine.task_graph(rows)
    titles = {k: engine.TASK.fullmatch(t["title"])[2] for k, t in tasks.items()}
    name = engine.norm(target)
    if re.fullmatch(engine.ID, name):
        matches = [k for k, row in tasks.items() if row["id"] == name]
    else:
        matches = [k for k in tasks if engine.norm(titles[k]) == name]
    if len(matches) != 1:
        hint = ("Several tasks match. Use a current ID from /plan." if matches else
                "No matching task in the primary project. Use its exact title or current ID.")
        return {"status": "clarify", "answer": hint, "evidence": [], "omitted": 0, "ambiguous": bool(matches)}

    key = matches[0]
    _, items, _ = analyze(engine, rows, 0)
    by_id = {item["id"]: item for item in items}
    groups = {k: by_id[t["id"]]["group"] if t["id"] in by_id else "done" for k, t in tasks.items()}
    edges = {k: [] for k in tasks}
    for k, row in tasks.items():
        for dep in engine.dependencies(row):
            if dep in tasks:
                if mode == "impact":
                    edges[dep].append(k)
                else:
                    edges[k].append(dep)

    # Show a shared prerequisite once. Each edge cites its immediate parent.
    root = tasks[key]
    primary = by_id.get(root["id"])
    lines = [primary["line"] if primary else f"Done · {titles[key]} [{root['id']}] — {root['text']}"]
    refs = list(primary["refs"]) if primary else [root["id"]]
    if mode == "trace" and primary and items[0] is primary and groups[key] == "ready":
        ready = [item for item in items if item["group"] == "ready"]
        if len(ready) == 1:
            lines.append("Only one task is ready in this project.")
        else:
            other = ready[1]
            today = engine.dt.date.today().isoformat()
            criteria = (
                ("earlier urgent deadline", lambda i: urgency(i["effective_due"], today)),
                ("higher effective priority", lambda i: i["effective_priority"]),
                ("earlier upcoming deadline", lambda i: i["effective_due"]),
                ("more downstream work", lambda i: i["downstream"]),
                ("higher stored priority", lambda i: i["priority"]),
                ("older update", lambda i: i["updated"]),
            )
            reason = next((why for why, field in criteria if field(primary) != field(other)), "stable display order")
            lines.append(f"First of {len(ready)} ready tasks · ahead of [{other['id']}] because of {reason}.")
            refs.extend(other["refs"])
    queue = [(key, None)]
    seen = {key}
    omitted = 0
    for node, parent in queue:
        if parent is not None:
            row = tasks[node]
            group = groups[node]
            if mode == "impact":
                relation = "Depends on"
                if group == "waiting" and parent == key and groups[key] == "ready":
                    needs = [d for d in engine.dependencies(row) if groups.get(d) != "done"]
                    if needs == [key]:
                        relation = "Ready after"
            else:
                relation = "Required by"
            line = f"{relation} [{tasks[parent]['id']}] · {group} · {titles[node]} [{row['id']}]"
            if group == "blocked":
                line += " — " + row["text"]
            if group == "scheduled":
                line += " · due " + row["due"]
            if len(lines) >= 8 or engine.size("\n".join([*lines, line])) > BUDGET - 85:
                omitted += 1
                continue
            lines.append(line)
            refs.append(row["id"])
        if mode == "trace" and groups[node] == "done":
            continue
        for child in sorted(edges[node], key=lambda k: (engine.norm(titles[k]), k)):
            if child not in seen:
                queue.append((child, node))
                seen.add(child)
    if omitted:
        lines.append("Some branches omitted. Ask about an intermediate task.")
    elif mode == "impact" and len(lines) == 1:
        lines.append("No dependent tasks recorded.")
    elif mode == "trace" and not engine.dependencies(root):
        lines.append("No prerequisites recorded.")
    records = {t["id"]: t for t in tasks.values()}
    evidence = [{k: records[i][k] for k in ("id", "source", "updated", "confidence")} for i in dict.fromkeys(refs)]
    prerequisites = [tasks[d]["id"] if d in tasks else None for d in engine.dependencies(root)]
    return {"status": "found", "task_id": root["id"], "title": titles[key], "group": groups[key],
            "prerequisites": prerequisites,
            "answer": "\n".join(lines), "evidence": evidence, "omitted": omitted}
