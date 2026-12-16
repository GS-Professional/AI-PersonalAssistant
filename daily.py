"""Local read-only planning across a host-selected list of projects."""
import planning


MODES = ("today", "overview", "attention", "goals")


def count(n, noun):
    return f"{n} {noun}" + ("" if n == 1 else "s")


def scope(engine, project, extra):
    engine.require(isinstance(extra, (list, tuple)) and len(extra) <= 15, "Select up to 15 additional projects")
    return tuple(dict.fromkeys(engine.slug(name) for name in (project, *extra)))


def agenda(engine, projects, goals, mode, page, today):
    """Build a bounded page from one revision. No model input or persisted read markers."""
    ready, alerts, overview, objectives = [], [], [], []
    cited = {}
    linked = {}
    for goal in goals:
        if not engine.active(goal):
            continue
        project = goal.get("goal_project")
        if project and project not in projects:
            continue
        key = goal["id"]
        cited[key] = goal
        if project and goal["confidence"] != "low":
            linked.setdefault(project, key)
        label = project or "Personal"
        if goal["confidence"] == "low":
            label += " · verify"
        objectives.append({"project": project, "line": f"{label} · {goal['text']} [{key}]", "refs": [key]})

    def rank(item):
        due = item["effective_due"]
        return (*planning.urgency(due, today), engine.PRIORITIES.index(item["effective_priority"]),
                due or "z", item["project"] not in linked, -item["downstream"],
                engine.PRIORITIES.index(item["priority"]), item["updated"], item["project"],
                engine.norm(item["title"]), item["id"])

    for project, (rows, questions) in projects.items():
        if mode == "goals":
            continue
        counts, items, records = planning.analyze(engine, rows, questions, today)
        cited.update(records)
        summary = (f"{project} · {counts['ready']} ready, {counts['waiting']} waiting, "
                   f"{counts['blocked']} blocked, {counts['review']} to verify, {count(questions, 'question')}")
        project_goal = next((r for r in rows if engine.active(r) and r["title"] == "Goal"), None)
        refs = []
        if project_goal:
            goal_id = project_goal["id"]
            cited[goal_id] = project_goal
            refs.append(goal_id)
            prefix = "Verify goal" if project_goal["confidence"] == "low" else "Goal"
            summary += f"\n  {prefix} · {project_goal['text']} [{goal_id}]"
        overview.append({"project": project, "counts": counts, "line": summary, "refs": refs})
        if questions:
            alerts.append((3, "", {"project": project, "refs": [],
                                   "line": f"{project} · {questions} unresolved. Open this project's /questions."}))
        for item in items:
            entry = {**item, "project": project, "refs": list(item["refs"])}
            tags = []
            due = item.get("due")
            if due and due <= today:
                tags.append("overdue" if due < today else "due today")
            if item["group"] == "ready":
                if project in linked:
                    entry["refs"].append(linked[project])
                    entry["line"] += f", linked goal [{linked[project]}]"
                ready.append(entry)
            if item["group"] in ("blocked", "review", "context"):
                tags.append({"blocked": "blocked", "review": "verify", "context": "recorded"}[item["group"]])
            if item.get("updated") and engine.age(item["updated"]) >= planning.REVIEW_DAYS:
                tags.append("check progress")
            if tags:
                level = 0 if due and due < today else 1 if due == today else 2
                alerts.append((level, due or "z", {**entry, "line": f"{project} · {', '.join(tags)}\n  {item['line']}"}))

    ready.sort(key=rank)
    alerts.sort(key=lambda a: (a[0], a[1], a[2]["project"], a[2].get("id", "")))
    if mode == "today":
        entries = []
        for pos, item in enumerate(ready[:3], 1):
            due = item["effective_due"]
            flag = ""
            if due and due <= today:
                label = "overdue" if due < today else "due today"
                flag = " · " + (label if due == item["due"] else f"prerequisite for work {label}")
            entries.append({**item, "line": f"{pos}. {item['project']}{flag}\n  {item['line']}"})
        heading = f"{today} · {count(len(entries), 'suggestion')} from {count(len(ready), 'ready task')}."
        if not entries:
            heading += " No ready task recorded."
        if alerts:
            heading += f" {count(len(alerts), 'item')} in /attention."
        if objectives:
            heading += f" {count(len(objectives), 'active goal')} in /goals."
    elif mode == "attention":
        heading, entries = f"{today} · {count(len(alerts), 'item')} to check.", [x[2] for x in alerts]
    elif mode == "overview":
        heading, entries = f"{today} · {count(len(overview), 'selected project')}.", overview
    else:
        heading, entries = f"{count(len(objectives), 'active personal goal')} in scope.", objectives

    pages, used = [[]], 0
    limit = planning.BUDGET - engine.size(heading) - 64
    for entry in entries:
        cost = engine.size(entry["line"]) + 1
        engine.require(cost <= limit, "Entry exceeds daily display budget")
        if used + cost > limit or len(pages[-1]) == 8:
            pages.append([])
            used = 0
        pages[-1].append(entry)
        used += cost
    engine.require(type(page) is int and 1 <= page <= len(pages), "Unknown daily page")
    selected = pages[page - 1]
    lines = [heading, *(i["line"] for i in selected)]
    if page < len(pages):
        lines.append(f"Continue with /{mode} {page + 1}.")
    evidence = [{k: cited[ref][k] for k in ("id", "source", "confidence", "updated")}
                for ref in dict.fromkeys(r for item in selected for r in item["refs"])]
    return {"status": "found" if entries else "not_stored", "date": today, "mode": mode,
            "page": page, "pages": len(pages), "answer": "\n".join(lines), "evidence": evidence,
            "items": selected, "omitted": len(entries) - len(selected), "ready_count": len(ready),
            "attention_count": len(alerts), "goal_count": len(objectives)}
