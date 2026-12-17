#!/usr/bin/env python3
"""Local project assistant. All model-facing operations return data, never shell commands."""
import argparse
import hashlib
import hmac
import json
import re
import subprocess
import sys
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path

import consolidation
import daily
import episodes
import extraction
import personal
import planning
import quality
import routines
import workplan

# Import the trusted sibling CLI, never executable code from a supplied memory root.
_loader = SourceFileLoader("memory_engine", str(Path(__file__).resolve().with_name("mem")))
engine = module_from_spec(spec_from_loader(_loader.name, _loader))
_loader.exec_module(engine)
require = engine.require
TASK = engine.TASK
task_state = engine.task_state
SLOTS = {"goal": "Goal", "progress": "Progress", "next": "Next action", "blocker": "Blocker"}
SKIP_WORDS = set("""
a an the are is was were do does did what where how who when why which in and or for from of
at about to with me my our you we i have has had it on this that now please tell recall remember
show give project projects current currently can could would should before previously earlier history
""".split())


def words(text):
    return set(re.findall(r"\w+", text.casefold()))


def route(question, project=None):
    """Small local fallback. A host can explicitly select a mode for other languages."""
    q = engine.norm(question).rstrip("?!.,")
    if q in {"audit memory", "review memory quality", "check for conflicting memories", "review project memory"}:
        return "audit"
    if q in {"plan my day", "what should i work on today", "what should i do today", "today's plan"}:
        return "today"
    if q in {"what should i focus on", "what should i focus on today", "pick one task for me",
             "recommend a task", "what should i tackle first"}:
        return "focus"
    if q in {"what needs my attention", "what needs attention", "show my commitments"}:
        return "attention"
    if q in {"show my follow-ups", "show my followups", "what needs follow-up", "what should i follow up on"}:
        return "followups"
    if q in {"plan my week", "what's due this week", "what is due this week", "show the next seven days"}:
        return "week"
    if q in {"show my goals", "what are my personal goals", "what are my goals", "how are my goals going"}:
        return "goals"
    if q in {"show my projects", "project overview", "how are my projects going"}:
        return "overview"
    if project:
        q = re.sub(r" (?:on|for|in) (?:the )?" + re.escape(project) + r"(?: project)?$", "", q)
    if q in {"resume", "continue", "pick up where we left off"} or re.search(
            r"\b(where were we|where did we leave off|catch me up|project status)\b", q):
        return "resume"
    if re.search(r"\b(previously|before|histor(?:y|ical)|used to|superseded|archived)\b", q):
        return "history"
    if re.search(r"\b(my preferences?|how (?:do|would) i (?:like|prefer)|my answer style)\b", q):
        return "preferences"
    if re.fullmatch(r"(?:what(?:'s| is) next|what should (?:i|we) (?:do|work on) (?:first|next)|"
                    r"which task (?:is next|should (?:i|we) (?:do|start|prioritize)(?: next)?))"
                    r"(?: (?:on|for|in) (?:this |the )?project)?", q):
        return "next"
    if re.search(r"\b(project plan|task (?:order|priorities|dependencies)|prioritize (?:my |our )?tasks|"
                 r"what(?:'s| is) ready to (?:start|work on)|which tasks are ready)\b", q):
        return "plan"
    if re.search(r"\b(what(?:'s| is) (?:left|next)|next (?:steps?|actions?)|tasks?|pending|todo|to do|blockers?|blocked)\b", q):
        return "tasks"
    if re.search(r"\b(my|we|our|project|remember|recall|decided?|decision|chosen|choose|chose|agreed)\b", q):
        return "search"
    return "skip"


def priority(row):
    title = row["title"]
    return {"Goal": 0, "Progress": 1, "Blocker": 2, "Next action": 3}.get(
        title, {"blocked": 2, "open": 4, "done": 7}.get(task_state(row), 5 if row["kind"] == "decision" else 6))


def local_rows(root, name):
    if not engine.file_at(root, name).exists():
        return []
    return engine.parse(name, engine.read(root, name))[1]


def pending_questions(notes, project):
    """Line numbers are meaningful only at the accompanying Git revision."""
    prefix = f"? {project} / "
    result = {}
    for i, note in enumerate(notes, 1):
        body = note.partition(" — ")[2]
        if body.startswith(prefix):
            result[i] = body[len(prefix):]
    return result


def answer(root, project, context, question="", mode="auto", *, include_excerpts=False, page=1, include_projects=()):
    """Return bounded extractive evidence for one project or one chosen SOUL."""
    path = engine.subject("projects/" + engine.slug(project))
    profile = engine.soul(context)
    require(mode in {"auto", "resume", "tasks", "plan", "next", "search", "preferences", "history", "skip", "questions",
                     "audit", "related", "trace", "impact", "inbox", "session", "sessions", "schedule", "brief",
                     *daily.MODES, *personal.MODES},
            "Unknown mode")
    if mode == "auto":
        episode = episodes.query(question, project)
        recall = personal.recall_query(question)
        routine = routines.query(question, project)
        if routine:
            mode, question = routine
        elif episode:
            mode, question = episode
        elif recall:
            mode, question = "recall", recall
        else:
            mode = route(question, project)
        if mode == "skip" and engine.slug(project) in re.findall(r"[\w-]+", question.casefold()):
            mode = "search"
    if mode == "skip":
        return {"status": "skipped", "evidence": [], "answer": "No memory lookup requested."}

    root = Path(root).resolve()
    with engine.locked(root, False, 10):
        require(engine.file_at(root, profile).exists(), "Unknown context")
        require(not engine.git(root, "status", "--porcelain"), "Review uncommitted edits before recall.")
        revision = engine.head(root)
        if mode in ("session", "sessions"):
            result = episodes.lookup(engine, root, path, mode, question, page)
            return {**result, "project": project, "context": context, "revision": revision}
        if mode == "inbox":
            result = consolidation.inbox(engine, root, page)
            return {**result, "revision": revision}
        if mode in personal.MODES:
            result = personal.lookup(engine, root, project, context, mode, question, page)
            if mode == "health":
                notes = engine.inbox_notes(engine.read(root, "inbox.md"))
                questions = len(pending_questions(notes, project))
                captures = sum(not n.partition(" — ")[2].lstrip().startswith("?") for n in notes)
                result["counts"].update(project_questions=questions, shared_captures=captures)
                result["answer"] += (f"\nProject questions {questions} (/questions)"
                                     f" · shared captures {captures} (/inbox)")
            return {**result, "project": project, "context": context, "revision": revision}
        if mode == "brief":
            notes = engine.inbox_notes(engine.read(root, "inbox.md"))
            result = routines.brief(engine, project, local_rows(root, path), len(pending_questions(notes, project)),
                                    page, engine.dt.date.today().isoformat())
            return {**result, "project": project, "context": context, "revision": revision}
        if mode in (*daily.MODES, "schedule"):
            names = daily.scope(engine, project, include_projects)
            goals = local_rows(root, engine.goals(context)) if mode in ("goals", "today", "attention", "week", "focus") else []
            projects = {name: ([], 0) for name in names}
            if mode != "goals":
                notes = [line for line in engine.read(root, "inbox.md").splitlines()[1:] if line]
                for name in names:
                    rows = local_rows(root, engine.subject("projects/" + name))
                    projects[name] = (rows, len(pending_questions(notes, name)))
            today = engine.dt.date.today().isoformat()
            result = (routines.schedule(engine, projects, question, page, today) if mode == "schedule"
                      else daily.agenda(engine, projects, goals, mode, page, today))
            return {**result, "context": context, "projects": list(names), "revision": revision}
        if mode == "questions":
            notes = [line for line in engine.read(root, "inbox.md").splitlines()[1:] if line]
            pending = pending_questions(notes, project)
            if question:
                require(question.isdecimal() and int(question) in pending, "No question at this project line")
                pending = {int(question): pending[int(question)]}
            groups = engine.pages(pending.items(), lambda item: engine.size(str(item[0]) + ". " + item[1]) + 1,
                                  2000, 8)
            selected = dict(engine.select_page(groups, page))
            return {"project": project, "context": context, "revision": revision, "mode": mode,
                    "page": page, "pages": len(groups), "omitted": len(pending) - len(selected),
                    "status": "found" if pending else "not_stored", "questions": selected}
        name = profile if mode == "preferences" else path
        rows = local_rows(root, name)
        if mode in ("trace", "impact"):
            result = planning.trace(engine, rows, engine.clean(question), mode)
            return {**result, "mode": mode, "revision": revision, "project": project, "context": context}
        if mode in ("audit", "related"):
            questions = 0
            if mode == "audit":
                notes = [line for line in engine.read(root, "inbox.md").splitlines()[1:] if line]
                questions = len(pending_questions(notes, project))
            result = quality.inspect(engine, rows, mode, question, page, questions)
            return {**result, "project": project, "context": context, "revision": revision, "mode": mode}
        if mode in ("plan", "next"):
            notes = [line for line in engine.read(root, "inbox.md").splitlines()[1:] if line]
            result = planning.recommend(engine, rows, mode, page, len(pending_questions(notes, project)))
            return {**result, "project": project, "context": context, "revision": revision, "mode": mode}
        if mode == "history":
            rows += local_rows(root, "archive/" + path)
            rows = [r for r in rows if r["status"] != "active" and r["source"] != "ai-suggested"]
        else:
            rows = [r for r in rows if engine.active(r)]
    contested = set()
    if mode in ("search", "resume"):
        for left, right, (kind, _) in quality.issues(engine, rows):
            if kind == "conflict":
                contested.update((left["id"], right["id"]))
    terms = words(question) - SKIP_WORDS - words(project)
    rows.reverse()  # Last entry wins a date tie in display order only.
    rows.sort(key=lambda r: r["updated"], reverse=True)
    if mode == "tasks":
        rows = [r for r in rows if task_state(r) in ("open", "blocked") or r["title"] in ("Blocker", "Next action")]
        if words(question) & {"blocker", "blockers", "blocked"}:
            rows = [r for r in rows if task_state(r) == "blocked" or r["title"] == "Blocker"]
        rows.sort(key=priority)
    elif mode == "resume":
        rows.sort(key=priority)
    elif mode == "preferences":
        rows = [r for r in rows if r["kind"] == "preference"]
    else:
        decision = bool(terms & {"decide", "decided", "decision", "decisions", "choose", "chose", "chosen", "agreed"})
        if decision:
            rows = [r for r in rows if r["kind"] == "decision"]
            terms -= {"decide", "decided", "decision", "decisions", "choose", "chose", "chosen", "agreed"}
        if terms:
            scores = {r["id"]: quality.search_score(r, terms) for r in rows}
            rows = [r for r in rows if scores[r["id"]][0]]
            rows.sort(key=lambda r: scores[r["id"]], reverse=True)
        elif not decision and mode == "search":
            rows = []

    budget = {"preferences": 400, "history": 1000, "resume": 2000}.get(mode, 1500)
    hits = []
    for row in rows:
        label = "Uncertain · " if row["confidence"] == "low" else ""
        if row["id"] in contested:
            label += "Possible conflict · see /audit · "
        if mode in ("search", "resume") and quality.aging(engine, row):
            label += "Check freshness · "
        if mode == "history":
            label += row["status"].capitalize() + " · "
        line = f"{label}{row['title']} — {row['text']} [{row['id']}]"
        if task_state(row):
            if "minutes" in row:
                line += f" · {row['minutes']} min"
            if "due" in row:
                line += f" · due {row['due']}"
            if "repeat" in row:
                line += f" · repeats {row['repeat']}"
            if "followup" in row:
                line += f" · follow up {row['followup']}"
        hits.append((line, row))
    groups = engine.pages(hits, lambda pair: engine.size(pair[0]) + 1, budget, 8)
    selected = engine.select_page(groups, page)
    lines = [line for line, _ in selected]
    evidence = [{k: r[k] for k in ("id", "source", "source_ref", "confidence", "updated", "status",
                                   "supersedes", "superseded_by") if k in r} for _, r in selected]
    if include_excerpts:
        # Attach whole rendered blocks. Splitting answer text on newlines would
        # misattribute evidence for user-edited multiline Markdown.
        for item, line in zip(evidence, lines):
            item["excerpt"] = line
    missing = "No matching evidence in the selected scope." if rows == [] else "Narrow the lookup."
    return {"status": "found" if lines else ("omitted" if rows else "not_stored"),
            "page": page, "pages": len(groups),
            "project": project, "context": context, "revision": revision, "mode": mode,
            "answer": "\n".join(lines) or missing, "evidence": evidence, "omitted": len(rows) - len(lines)}


def candidate(event):
    """Validate host assertions. A suggestion or a temporary turn is never evidence."""
    engine.options(event, ("type", "source", "text"),
                   ("type", "source", "text", "title", "state", "replaces", "source_ref", "confidence", "due"))
    category = event["type"]
    if "due" in event:
        require(category == "task" and event.get("state") == "open" and "replaces" not in event
                and engine.valid_date(event["due"]), "An initial deadline requires a new open task and ISO date")
    require(category in (*SLOTS, "task", "decision", "fact", "question", "temporary"), "Unknown event type")
    require(event["source"] in engine.SOURCES, "Invalid source")
    text = engine.clean(event["text"])
    if event["source"] == "ai-suggested" or category == "temporary" or engine.NOISE.search(text):
        return None
    if category == "question":
        return {"text": text}
    if category in SLOTS:
        require("title" not in event, "This event has a fixed title")
        title = SLOTS[category]
    else:
        title = engine.clean(event.get("title"), maximum=80)
        require(engine.norm(title) not in {engine.norm(t) for t in SLOTS.values()} and
                not title.casefold().startswith("task ["), "Reserved project title")
    if category == "task":
        require(event.get("state") in ("open", "blocked", "done"), "Expected open, blocked or done")
        title = f"Task [{event['state']}] {title}"
        text = event["state"].capitalize() + " · " + text
    else:
        require("state" not in event, "Only tasks have state")
    value = {"kind": "decision" if category == "decision" else "fact", "title": title, "text": text,
             "source": event["source"], "confidence": event.get("confidence", "medium")}
    if "due" in event:
        value["due"] = event["due"]
    if event.get("source_ref"):
        value["source_ref"] = engine.clean(event["source_ref"])
    if event["source"] == "document":
        require(value.get("source_ref"), "Document requires source_ref")
    return value


def topic(title):
    match = TASK.fullmatch(title)
    return ("task", engine.norm(match[2])) if match else ("claim", engine.norm(title))


def goal_changes(memory, project, edits):
    """Personal goals are local user actions outside any model classification."""
    require(isinstance(edits, list) and len(edits) <= 12, "Expected up to 12 goal edits")
    path = engine.goals(memory.context)
    report, changed = [], []
    known = {r["id"]: r for r in memory.rows.get(path, []) if engine.active(r)
             and r.get("goal_project") in (None, project)}
    for edit in edits:
        engine.options(edit, ("op",), ("op", "text", "id", "project", "value"))
        if edit["op"] == "add":
            engine.options(edit, ("op", "text"), ("op", "text", "project"))
            require("project" not in edit or edit["project"] == project, "Goal project mismatch")
            text = engine.clean(edit["text"], maximum=300)
            require(not any(pattern.search(text) for pattern in
                            (extraction.SENSITIVE, extraction.TEMPORARY, extraction.WITHDRAW, engine.NOISE)),
                    "Omit sensitive, temporary or withdrawn content")
            duplicate = next((r for r in known.values() if engine.norm(r["text"]) == engine.norm(text)), None)
            if duplicate:
                require(duplicate.get("goal_project") == edit.get("project"), "Goal already recorded with another scope")
                report.append({"action": "unchanged", "id": duplicate["id"]})
                continue
            item = {"kind": "goal", "source": "user", "about": "self", "text": text,
                    "confidence": "high", "title": text[:100]}
            if "project" in edit:
                item["goal_project"] = project
            changed.append(memory.add(item))
            report.append({"action": "add_goal", "after": item})
        elif edit["op"] in ("progress", "target"):
            engine.options(edit, ("op", "id", "value"), ("op", "id", "value"))
            key, field, value = edit["id"], edit["op"], edit["value"]
            require(isinstance(key, str) and key in known, "Expected an active goal in this context and scope")
            row = known[key]
            check = engine.valid_progress if field == "progress" else engine.valid_date
            require(value is None or check(value), "Invalid goal progress or target date")
            if row.get(field) == value:
                report.append({"action": "unchanged", "id": key})
                continue
            report.append({"action": "goal_" + field, "id": key, "goal": row["text"],
                           "before": row.get(field), "after": value})
            if value is None:
                row.pop(field)
            else:
                row[field] = value
            row["updated"] = memory.date
            memory.touched.add(path)
            if key not in changed:
                changed.append(key)
        else:
            engine.options(edit, ("op", "id"), ("op", "id"))
            require(edit["op"] in ("achieve", "retire") and isinstance(edit["id"], str)
                    and edit["id"] in known, "Expected an active goal in this context and primary scope")
            old = known.pop(edit["id"])
            require(old["id"] not in changed, "Save goal changes separately from archival")
            report.append({"action": edit["op"] + "_goal", "before": dict(old)})
            memory.act("forget", {"id": old["id"], "reason": "Goal achieved" if edit["op"] == "achieve"
                                  else "Goal retired"})
            changed.append(old["id"])
    return report, changed


def build_plan(memory, project, payload):
    """Translate reviewed events into the same actions used by mem consolidate."""
    engine.options(payload, ("revision", "project", "context"),
                   ("revision", "project", "context", "summary", "events", "read", "resolve", "planning",
                    "goals", "maintenance", "personal", "inbox", "steps"))
    require(payload["revision"] == engine.head(memory.root), "Stale revision. Reload before review.")
    require(payload["project"] == project and payload["context"] == memory.context, "Scope mismatch")
    if "steps" in payload:
        return workplan.build(engine, memory, project, payload)
    if "inbox" in payload:
        return consolidation.plan(engine, memory, project, payload, candidate, topic)
    require("events" in payload and "summary" in payload, "Expected events and summary")
    events = payload["events"]
    require(isinstance(events, list) and len(events) <= 24, "Expected up to 24 events")
    path = engine.subject("projects/" + project)
    current = [b for b in memory.rows.get(path, []) if b["status"] == "active"]
    # Supersession mutates engine rows. Keep the reviewed before-image stable.
    known = {b["id"]: dict(b) for b in current if engine.active(b)}
    settings = payload.get("planning", [])
    require(isinstance(settings, list) and len(settings) <= 24, "Expected up to 24 task edits")
    edits, events = [], list(events)
    for edit in settings:
        if not isinstance(edit, dict) or "complete" not in edit:
            edits.append(edit)
            continue
        engine.options(edit, ("id", "complete"), ("id", "complete"))
        key = edit["id"]
        require(edit["complete"] is True and isinstance(key, str) and key in known
                and task_state(known[key]) in ("open", "blocked"), "Expected an unfinished primary task")
        title = TASK.fullmatch(known[key]["title"])[2]
        events.append({"type": "task", "title": title, "state": "done", "source": "user",
                       "text": f"{title} completed.", "replaces": key})
    require(len(events) <= 24, "Review up to 24 events and completions together")
    actions, report, retired, touched = [], [], set(), set()
    pending = pending_questions(memory.notes(), project)
    resolve = payload.get("resolve", [])
    require(isinstance(resolve, list) and all(type(i) is int and i in pending for i in resolve)
            and len(set(resolve)) == len(resolve), "Invalid question for this project and revision")
    for i in resolve:
        actions.append({"op": "drop", "line": i})
        report.append({"action": "resolve", "line": i, "question": pending.pop(i)})
    candidates = [candidate(event) for event in events]
    pairs = {}
    claims = [dict(item, event=i) for i, item in enumerate(candidates, 1) if item and "kind" in item]
    for left, right, match in quality.issues(engine, claims):
        for a, b in ((left, right), (right, left)):
            pairs.setdefault(a["event"], []).append({"event": b["event"], "kind": match[0], "reason": match[1]})
    for index, (event, item) in enumerate(zip(events, candidates), 1):
        if not item:
            report.append({"event": index, "action": "skip"})
            continue
        replace = event.get("replaces")
        if "replaces" in event:
            require(replace in known and event["type"] != "question", "Invalid replacement in this project")
        action = {"op": "ask"}
        conflicting = []
        warnings = pairs.get(index, []).copy()
        if event["type"] != "question":
            key = topic(item["title"])
            require(key not in touched, "Combine repeated topics before review")
            touched.add(key)
            matches = [b for b in current if topic(b["title"]) == key]
            duplicate = next((b for b in known.values() if engine.norm(b["text"]) == engine.norm(item["text"])), None)
            if replace:
                old = known[replace]
                require(topic(old["title"]) == key and old["kind"] == item["kind"],
                        "Replacement must match the original topic and kind")
                require(not duplicate or duplicate["id"] == replace, "Another claim already has this text")
            if duplicate and not (matches and duplicate not in matches):
                require("due" not in item or item["due"] == duplicate.get("due"),
                        "Edit the existing task deadline by ID")
                report.append({"event": index, "action": "unchanged", "id": duplicate["id"]})
                continue
            for row in known.values():
                if row["id"] != replace and (match := quality.compare(engine, item, row)):
                    warnings.append({"id": row["id"], "kind": match[0], "reason": match[1]})
            if warnings or (matches and (len(matches) != 1 or not replace)):
                conflicting = list(dict.fromkeys([b["id"] for b in matches] +
                                                 [w["id"] for w in warnings if "id" in w]))
            elif replace:
                retired.add(replace)
                action = {"op": "supersede", "id": replace,
                          **{k: v for k, v in item.items() if k != "kind"}}
            else:
                action = {"op": "add", "group": "projects", "about": project, **item}

        if action["op"] == "ask":
            require("due" not in item, "Resolve the conflicting task before assigning a deadline")
            note = f"{project} / {item.get('title', 'Question')} — {item['text']}"
            engine.clean(note, maximum=700)
            question = note.split(" / ", 1)[1]
            if question in pending.values():
                report.append({"event": index, "action": "already_pending"})
                continue
            pending[len(memory.notes()) + 1] = question
            change = {"event": index, "action": "ask", "note": note, "conflicts": conflicting}
            if warnings:
                change["findings"] = warnings
            if "source_ref" in event:
                change["source_ref"] = engine.clean(event["source_ref"])
            report.append(change)
        else:
            note = item["text"]
            report.append({"event": index, "action": action["op"], "after": item,
                           "before": known.get(replace)})
            if replace and task_state(item) == "done" and "repeat" in known[replace]:
                old = known[replace]
                require(item["confidence"] != "low", "Confirm this occurrence before advancing")
                report[-1]["next_occurrence"] = {"title": old["title"], "repeat": old["repeat"],
                                                 "due": engine.next_due(old, memory.date), "followup": None}
        # These notes only exist in RAM. prepare_batch consumes reviewed rows and
        # preserves open questions and the original inbox in the same commit.
        memory.inbox += f"- {memory.date} — {note}\n"
        actions.append({**action, "line": len(memory.notes())})

    plans = memory.plan_tasks(path, edits)
    require(not any(change["id"] in retired for change in plans),
            "Save the task transition before editing its planning settings")
    report.extend(plans)
    checks, updated = quality.maintain(engine, memory, path, payload.get("maintenance", []), retired)
    report.extend(checks)
    read = payload.get("read", [])
    require(isinstance(read, list) and all(k in known for k in read), "Read IDs must be active in this project")
    summary = engine.clean(payload["summary"])
    require(not engine.NOISE.search(summary), "Omit assistant operating state from the summary")
    batch = {"actions": actions, "summary": summary, "context": memory.context,
             "revision": payload["revision"], "read": sorted(set(read) - retired - set(updated))}
    goal_report, goal_ids = goal_changes(memory, project, payload.get("goals", []))
    private_report, private_ids = personal.apply(engine, memory, project, payload.get("personal", []), retired)
    if (path in memory.rows and (actions or plans or checks or not (goal_report or private_report))) or any(
            a["op"] == "add" for a in actions):
        batch["project"] = project
    return batch, report + goal_report + private_report, goal_ids + updated + private_ids


def checkpoint(root, project, context, payload, *, approval=None):
    """Preview by default. A trusted host supplies the digest only after human review."""
    root = Path(root).resolve()
    project = engine.slug(project)
    with engine.locked(root, approval is not None, 10):
        require(not engine.git(root, "status", "--porcelain"), "Working tree changed. Reconcile first.")
        memory = engine.Memory(root, context)
        memory.check()
        batch, report, extra_ids = build_plan(memory, project, payload)
        if "inbox" in payload and not batch["actions"]:
            require(approval is None, "No eligible captures to save")
            return {"status": "no_changes", "changes": report, "inbox_remaining": len(memory.notes())}
        session, changes, _ = engine.prepare_batch(memory, batch)
        quality.check_restorations(engine, memory, payload.get("maintenance", []))
        files = memory.changes()
        review = {"project": project, "context": context, "revision": batch["revision"],
                  "date": memory.date, "summary": batch["summary"], "changes": report,
                  "mark_read": batch["read"], "inbox_remaining": len(memory.notes())}
        raw = json.dumps([str(root), payload, review], sort_keys=True, allow_nan=False)
        digest = hashlib.sha256(raw.encode()).hexdigest()
        if approval is None:
            return {**review, "status": "preview", "digest": digest}
        require(isinstance(approval, str) and hmac.compare_digest(digest, approval), "Approval does not match preview")
        revision = engine.commit(root, files, f"checkpoint {session} {project}", report=False)
        changed_ids = [b["id"] for _, _, b in changes]
        changed_ids.extend(item["id"] for item in report if item["action"] == "plan")
        changed_ids.extend(extra_ids)
        return {"status": "saved", "revision": revision, "session": session,
                "records": changed_ids, "inbox_remaining": len(memory.notes())}


def prepare_events(root, project, context, payload, *, classify=None, packet=False):
    """Interpret selected lines locally, or delegate labels to the caller's model."""
    project = engine.slug(project)
    root = Path(root).resolve()
    notes, skipped = extraction.collect(engine, project, context, payload)
    with engine.locked(root, False, 10):
        require(engine.file_at(root, engine.soul(context)).exists(), "Unknown context")
        require(not engine.git(root, "status", "--porcelain"), "Review uncommitted edits before extraction.")
        revision = engine.head(root)
        require(payload.get("revision", revision) == revision, "Stale revision. Reload before extraction.")
        rows = [b for b in local_rows(root, engine.subject("projects/" + project)) if engine.active(b)]
    # No lock spans an external callback. A second revision check protects the preview.
    request = {"instructions": extraction.INSTRUCTIONS, "excerpts": dict(notes)}
    if packet:
        return {"status": "classification_request", "revision": revision,
                "request": request, "skipped": skipped}
    if "labels" in payload:
        require("revision" in payload and isinstance(payload["labels"], list),
                "Provide the packet revision and a list of labels")
    require(classify is None or "labels" not in payload, "Choose one classifier")
    labels = payload.get("labels")
    if classify is not None and notes:
        labels = classify(request)
        require(isinstance(labels, list), "Classifier must return a list")
        # Also reject stale empty classifications, which skip the checkpoint preview.
        with engine.locked(root, False, 10):
            require(engine.head(root) == revision and not engine.git(root, "status", "--porcelain"),
                    "Stale classification. Reload and review again.")
    events = extraction.extract(engine, notes, labels, skipped)
    events, repeated = extraction.reconcile(events, rows, candidate, topic, engine.norm)
    skipped.extend(repeated)
    if not events:
        return {"status": "no_changes", "revision": revision, "skipped": skipped}
    categories = ", ".join(dict.fromkeys(e["type"] for e in events))
    proposal = {"revision": revision, "project": project, "context": context,
                "summary": f"Reviewed {project} changes ({categories}).", "events": events}
    return {"status": "proposed", "proposal": proposal, "skipped": skipped}


def draft(root, project, context, payload, *, classify=None, packet=False):
    """Preview extracted events without any host-supplied edit targets."""
    result = prepare_events(root, project, context, payload, classify=classify, packet=packet)
    if result["status"] != "proposed":
        return result
    proposal, skipped = result["proposal"], result["skipped"]
    revision = proposal["revision"]
    review = checkpoint(root, project, context, proposal)
    if all(change["action"] in ("unchanged", "already_pending", "skip") for change in review["changes"]):
        return {"status": "no_changes", "revision": revision, "skipped": skipped}
    return {"status": "draft", "proposal": proposal, "review": review, "skipped": skipped}


def confirm(root, project, context, proposal, reader, writer):
    """Only the trusted terminal can provide the decision. Never consume it from stdin."""
    require(reader.isatty() and writer.isatty(), "Interactive terminal required")
    if isinstance(proposal, dict) and proposal.get("status") == "draft":
        # Discard any previous preview and digest. Only the locally regenerated view is trusted.
        proposal = proposal["proposal"]
    preview = checkpoint(root, project, context, proposal)
    if preview["status"] == "no_changes":
        return preview
    writer.write(json.dumps(preview, indent=2, ensure_ascii=True) + "\n")
    writer.write("Commit this checkpoint? Type SAVE to confirm: ")
    writer.flush()
    if reader.readline().rstrip("\r\n") != "SAVE":
        return {"status": "cancelled"}
    return checkpoint(root, project, context, proposal, approval=preview["digest"])


def unique_keys(pairs):
    data = {}
    for key, value in pairs:
        require(key not in data, "Duplicate JSON key")
        data[key] = value
    return data


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", required=True, type=Path)
    cli.add_argument("--project", required=True)
    cli.add_argument("--context", default="default")
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("plan").add_argument("--page", type=int, default=1)
    commands.add_parser("brief").add_argument("--page", type=int, default=1)
    schedule = commands.add_parser("schedule")
    schedule.add_argument("id", metavar="MINUTES")
    schedule.add_argument("--page", type=int, default=1)
    schedule.add_argument("--include-project", action="append", default=[])
    commands.add_parser("audit").add_argument("--page", type=int, default=1)
    links = commands.add_parser("related")
    links.add_argument("id")
    links.add_argument("--page", type=int, default=1)
    for op in ("trace", "impact"):
        commands.add_parser(op).add_argument("id", help="Exact task title or current ID")
    for op in personal.MODES:
        view = commands.add_parser(op)
        if op not in ("links", "health"):
            view.add_argument("id", metavar="QUERY" if op == "recall" else "ID")
        view.add_argument("--page", type=int, default=1)
    for mode in daily.MODES:
        view = commands.add_parser(mode)
        view.add_argument("--include-project", action="append", default=[])
        view.add_argument("--page", type=int, default=1)
    for op in ("resume", "tasks", "next", "preferences", "questions", "review", "draft", "packet", "confirm"):
        command = commands.add_parser(op)
        if op in ("resume", "tasks", "questions"):
            command.add_argument("--page", type=int, default=1)
    for op in ("session", "sessions"):
        session = commands.add_parser(op)
        session.add_argument("id", nargs="?", default="", metavar="WHEN")
        session.add_argument("--page", type=int, default=1)
    ask = commands.add_parser("ask")
    ask.add_argument("question")
    ask.add_argument("--page", type=int, default=1)
    ask.add_argument("--mode", choices=("auto", "search", "history", "skip"), default="auto")
    commands.add_parser("save").add_argument("--approval", required=True)
    args = cli.parse_args()
    scope = (args.root, args.project, args.context)
    try:
        if args.command in ("review", "save", "draft", "packet", "confirm"):
            raw = sys.stdin.buffer.read(65537)
            require(len(raw) <= 65536, "Checkpoint exceeds 64 KiB")
            payload = json.loads(raw, object_pairs_hook=unique_keys)
            if args.command in ("draft", "packet"):
                result = draft(*scope, payload, packet=args.command == "packet")
            elif args.command == "confirm":
                with open("/dev/tty", "r", encoding="utf-8") as reader, open("/dev/tty", "w", encoding="utf-8") as writer:
                    result = confirm(*scope, payload, reader, writer)
            else:
                result = checkpoint(*scope, payload, approval=getattr(args, "approval", None))
        elif args.command == "ask":
            result = answer(*scope, args.question, args.mode, page=args.page)
        else:
            result = answer(*scope, getattr(args, "id", ""), mode=args.command, page=getattr(args, "page", 1),
                            include_projects=getattr(args, "include_project", []))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (engine.Refusal, engine.Empty, OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"error": str(exc)[:240]}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
