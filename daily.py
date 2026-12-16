"""Local read-only planning across a host-selected list of projects."""
from datetime import date, timedelta

import planning


MODES = ("today", "overview", "attention", "goals", "followups", "week", "focus")


def count(n, noun):
    return f"{n} {noun}" + ("" if n == 1 else "s")


def scope(engine, project, extra):
    engine.require(isinstance(extra, (list, tuple)) and len(extra) <= 15, "Select up to 15 additional projects")
    return tuple(dict.fromkeys(engine.slug(name) for name in (project, *extra)))


def agenda(engine, projects, goals, mode, page, today):
    """Build a bounded page from one revision. No model input or persisted read markers."""
    ready, alerts, overview, objectives = [], [], [], []
    calendar, checks = [], []
    horizon = (date.fromisoformat(today) + timedelta(days=6)).isoformat()
    cited = {}
    linked = {}

    def dated(entry, when, label):
        flag = "overdue" if when < today else "today" if when == today else "upcoming"
        return {**entry, "date": when, "event": label, "timing": flag,
                "line": f"{when} · {flag} · {label}\n  {entry['line']}"}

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
        line = f"{label} · {goal['text']} [{key}]"
        if "progress" in goal:
            current, total = map(int, goal["progress"].split("/"))
            line += f" · {goal['progress']} ({100 * current // total}%)"
            if current == total:
                line += " · confirm achievement"
        target = goal.get("target")
        if target:
            line += f" · target {target}"
        entry = {"id": key, "project": project, "line": line, "refs": [key],
                 "target": target, "progress": goal.get("progress")}
        objectives.append(entry)
        if target and target <= horizon:
            item = dated(entry, target, "goal review")
            calendar.append(item)
            if target <= today:
                alerts.append((0 if target < today else 1, target, item))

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
                   f"{counts['blocked']} blocked, {counts['review']} to verify, "
                   f"{counts['scheduled']} scheduled, {count(questions, 'question')}")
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
            follow = item.get("followup")
            scoped = {**entry, "line": f"{project} · {item['line']}"}
            if due and due <= horizon:
                calendar.append(dated(scoped, due, "deadline and follow-up" if due == follow else "deadline"))
            if follow and follow <= horizon:
                check = dated(scoped, follow, "follow-up")
                if follow != due:
                    calendar.append(check)
                if follow <= today:
                    checks.append(check)
            if due and due <= today:
                tags.append("overdue" if due < today else "due today")
            if follow and follow <= today:
                tags.append("follow-up overdue" if follow < today else "follow up today")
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
                earliest = min(due or "z", follow or "z")
                level = 0 if earliest < today else 1 if earliest == today else 2
                alerts.append((level, earliest, {**entry, "line": f"{project} · {', '.join(tags)}\n  {item['line']}"}))

    ready.sort(key=rank)
    alerts.sort(key=lambda a: (a[0], a[1], a[2]["project"] or "", a[2].get("id", "")))
    for collection in (checks, calendar):
        collection.sort(key=lambda e: (e["date"], e["project"] or "", e["id"]))
    if mode == "focus":
        heading = f"{today} · {count(len(ready), 'ready task')} across selected projects."
        entries = []
        if not ready:
            heading += " No ready task recorded. Check /attention or /plan."
        else:
            top = ready[0]
            lines = [f"Focus on {top['project']} · {top['line']}"]
            refs = list(top["refs"])
            if len(ready) == 1:
                lines.append("This is the only ready task.")
            else:
                other = ready[1]
                # Explain the first actual difference in the same ordering used for /today.
                reasons = ("work due today or overdue", "earlier urgent deadline", "higher effective priority",
                           "earlier upcoming deadline", "a personal goal linked to this project",
                           "more downstream work", "higher stored priority", "older update",
                           "project name order", "title order", "stable ID order")
                criterion = next(reason for reason, a, b in zip(reasons, rank(top), rank(other)) if a != b)
                comparison = (f"Ranked ahead of {other['project']} · {other['title']} [{other['id']}]"
                              f" because of {criterion}.")
                if engine.size(lines[0] + comparison) <= planning.BUDGET - 245:
                    lines.append(comparison)
                    refs.extend(other["refs"])
                else:
                    lines.append(f"Deciding factor · {criterion}.")
            goal = linked.get(top["project"])
            if goal:
                detail = f"Linked goal · {cited[goal]['text']} [{goal}]"
                if engine.size("\n".join([*lines, detail])) <= planning.BUDGET - 200:
                    lines.append(detail)
            entries.append({**top, "line": "\n".join(lines), "refs": list(dict.fromkeys(refs))})
    elif mode == "today":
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
        if checks:
            first = checks[0]
            heading += (f" {count(len(checks), 'check')} due in /followups."
                        f"\nFirst follow-up · {first['date']} · {first['project']} · "
                        f"{first['title']} [{first['id']}]")
        if objectives:
            heading += f" {count(len(objectives), 'active goal')} in /goals."
    elif mode == "week":
        heading = f"{today} to {horizon}, including overdue work · {count(len(calendar), 'dated item')}."
        entries = calendar
    elif mode == "followups":
        heading, entries = f"{today} · {count(len(checks), 'follow-up')} due.", checks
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
    refs = [r for item in selected for r in item["refs"]]
    if mode == "today" and checks:
        refs.append(checks[0]["id"])
    evidence = [{k: cited[ref][k] for k in ("id", "source", "confidence", "updated")}
                for ref in dict.fromkeys(refs)]
    return {"status": "found" if entries else "not_stored", "date": today, "mode": mode,
            "page": page, "pages": len(pages), "answer": "\n".join(lines), "evidence": evidence,
            "items": selected, "omitted": len(entries) - len(selected), "ready_count": len(ready),
            "attention_count": len(alerts), "followup_count": len(checks), "goal_count": len(objectives)}
