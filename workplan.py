"""Compile a proposed set of new tasks into one reviewable project checkpoint."""
import re

import personal

FORMAT = "project-plan-v1"
REQUIRED = ("ref", "title", "text")
OPTIONAL = ("minutes", "priority", "due", "after", "followup", "repeat")


def parse_step(engine, argument):
    """Short local form. A reference is a temporary label, never a storage ID."""
    parts = [v.strip() for v in argument.split("|")]
    fields = parts[0].split()
    engine.require(len(parts) == 3 and len(fields) >= 2 and re.fullmatch("[0-9]{1,4}", fields[1]),
                   "Use /step REF MINUTES [AFTER ...] | TITLE | DETAIL")
    return validate(engine, {"ref": fields[0], "minutes": int(fields[1]), "after": fields[2:],
                             "title": parts[1], "text": parts[2]})


def validate(engine, step):
    engine.options(step, REQUIRED, (*REQUIRED, *OPTIONAL))
    key = engine.slug(step["ref"])
    engine.clean(key)
    title = personal.checked(engine, step["title"], 80)
    text = personal.checked(engine, step["text"])
    engine.require(not title.lower().startswith("task [") and len(text.split()) <= 54,
                   "Use a short task title and at most 54 words")
    deps = step.get("after", [])
    engine.require(isinstance(deps, list) and len(deps) <= 8 and
                   all(isinstance(d, str) and (re.fullmatch(engine.ID, d) or engine.slug(d)) for d in deps)
                   and len(set(deps)) == len(deps) and key not in deps, "Invalid prerequisites")
    if "minutes" in step:
        engine.require(type(step["minutes"]) is int and 1 <= step["minutes"] <= 1440, "Use 1 to 1440 minutes")
    engine.require(step.get("priority", "normal") in engine.PRIORITIES, "Invalid priority")
    for field in ("due", "followup"):
        engine.require(field not in step or engine.valid_date(step[field]), "Expected a calendar date")
    if "repeat" in step:
        engine.require(step["repeat"] in engine.CADENCES and "due" in step, "Set a recurrence and first due date")
    return {**step, "title": title, "text": text}


def build(engine, memory, project, payload):
    """Resolve even forward references in memory. Keep generated IDs out of the approval digest."""
    fields = ("project", "context", "revision", "steps")
    engine.options(payload, fields, fields)
    steps = payload["steps"]
    engine.require(isinstance(steps, list) and 1 <= len(steps) <= 24, "Supply one to 24 new tasks")
    path = engine.subject("projects/" + project)
    tasks, _ = engine.task_graph(memory.rows.get(path, []))
    existing = {row["id"]: row for row in tasks.values()}
    titles = {engine.norm(engine.TASK.fullmatch(row["title"])[2]) for row in existing.values()}
    aliases, edits, changes = {}, [], []
    steps = [validate(engine, item) for item in steps]
    for step in steps:
        key, title = step["ref"], engine.norm(step["title"])
        engine.require(key not in aliases and title not in titles, "Use distinct labels and new task titles")
        titles.add(title)
        aliases[key] = memory.add({"kind": "fact", "about": project, "group": "projects", "source": "user",
                                   "title": "Task [open] " + step["title"], "text": "Open · " + step["text"],
                                   "confidence": "high"})
    labels = {step["ref"]: step["title"] for step in steps}
    for step in steps:
        settings = {k: step[k] for k in OPTIONAL if k != "after" and k in step}
        prerequisites = []
        for ref in step.get("after", []):
            engine.require(ref in aliases or ref in existing, "Unknown prerequisite in this project")
            prerequisites.append({"ref": ref, "title": labels[ref] if ref in labels else existing[ref]["title"]})
        edits.append({"id": aliases[step["ref"]], **settings,
                      "depends_on": [aliases.get(d, d) for d in step.get("after", [])]})
        changes.append({"action": "add_task", "ref": step["ref"], "title": step["title"],
                        "text": step["text"], "after": prerequisites, **settings})
    memory.plan_tasks(path, edits)
    batch = {"revision": payload["revision"], "context": memory.context, "project": project,
             "summary": f"Approved {len(steps)} new tasks for {project}.", "actions": [], "read": []}
    return batch, changes, list(aliases.values())
