"""Explicit local personal recall and user-reviewed connections. No model access."""
from collections import defaultdict
import re

import extraction
import quality

MODES = ("recall", "connections", "timeline", "links", "health")
CATEGORIES = {"person": ("people", "fact"), "learn": ("knowledge", "fact"),
              "workflow": ("workflows", "procedure"), "prefer": ("core", "preference"),
              "identity": ("core", "identity")}
EDITS = {*CATEGORIES, "correct", "forget", "link", "unlink"}
STOP = set("what when where who which why how about know recall remember please tell have did does me my".split())
BUDGET = 2000


def recall_query(question):
    line = question.strip().rstrip("?!.")
    if line.casefold() == "who am i":
        return "my profile"
    general = re.fullmatch(r"(?:what do you (?:remember|know) about|recall|what have we stored about) (.+)",
                           line, re.I)
    if general:
        return general[1]
    person = re.fullmatch(r"(?:what|when) does ([a-z]+(?:-[a-z]+)*) prefer(?: (.+))?", line, re.I)
    if person:
        return f"people/{person[1].lower()} prefer {person[2] or ''}".strip()


def checked(engine, text, limit=360):
    text = engine.clean(text, maximum=limit)
    engine.require(not any(rule.search(text) for rule in (engine.NOISE, extraction.SENSITIVE, extraction.WITHDRAW,
                                                         extraction.TEMPORARY, extraction.TENTATIVE))
                   and not text.startswith((">", "~~~", "\x60\x60\x60")) and not text.endswith("?")
                   and len(text.split()) < 60 and engine.size(text) <= 400,
                   "Use a short confirmed statement without sensitive, quoted or temporary material")
    return text


def parse_edit(engine, op, argument):
    """Resolve command syntax separately from validation of the host checkpoint."""
    if op in ("link", "unlink"):
        parts = argument.split()
        engine.require(len(parts) == (2 if op == "link" else 1) and
                       all(re.fullmatch(engine.ID, part) for part in parts), "Use /link ID ID or /unlink LINK_ID")
        return {"op": op, "id": parts[0], **({"other": parts[1]} if op == "link" else {})}
    if op in ("correct", "forget"):
        key, _, text = argument.partition(" ")
        engine.require(re.fullmatch(engine.ID, key), "Use a current memory ID")
        return {"op": op, "id": key, "text": checked(engine, text)}
    about = "self"
    if CATEGORIES[op][0] != "core":
        about, _, argument = argument.partition(" ")
        engine.slug(about)
    title, sep, text = argument.partition("|")
    engine.require(sep, "Separate a short heading and a claim with |")
    return {"op": op, "about": about, "title": checked(engine, title, 80), "text": checked(engine, text)}


def remembered(engine, line):
    """Handle specific personal statements before the project note classifier."""
    match = extraction.personal_note(line)
    if not match:
        return None
    op, about, claim = match
    text = checked(engine, claim)
    purpose = re.search(r"\bprefers? .+ for (.{1,60})$", text.rstrip("."), re.I)
    title = "Preference for " + purpose[1] if purpose else engine.short_title(text)[:80]
    return {"op": op, "about": engine.slug(about), "title": title, "text": text}


def plain(row):
    return {k: row[k] for k in ("id", "title", "text", "source", "confidence", "updated", "status")}


def apply(engine, memory, project, edits, retired):
    """Apply to the temporary Memory instance. Never put generated IDs in the approval digest."""
    require = engine.require
    require(isinstance(edits, list) and len(edits) <= 24, "Expected at most 24 personal edits")
    context = memory.context
    scope = engine.links(context, project)
    original = set(memory.by_id)
    report, changed = [], []
    touched = set(retired)
    pairs = {engine.endpoints(row): row for row in memory.rows.get(scope, []) if engine.active(row)}

    def current(key, *, writable=False):
        require(isinstance(key, str) and key in original and key not in touched, "Invalid or repeated memory target")
        name, row = memory.by_id[key]
        require(engine.endpoint_in_scope(name, context, project) and engine.active(row),
                "Expected an active record in this scope")
        require(not writable or not name.startswith("projects/"), "Use the project review for project changes")
        return name, row

    # Apply edits before links so a relationship cannot silently target a retired claim.
    connections = []
    for edit in edits:
        engine.options(edit, ("op",), ("op", "id", "other", "about", "text", "title"))
        op = edit["op"]
        require(isinstance(op, str) and op in EDITS, "Unknown personal action")
        if op in ("link", "unlink"):
            connections.append(edit)
            continue
        text = checked(engine, edit.get("text"))
        if op in ("correct", "forget"):
            engine.options(edit, ("op", "id", "text"), ("op", "id", "text"))
            key = edit["id"]
            path, row = current(key, writable=True)
            touched.add(key)
            before = plain(row)
            if op == "forget":
                memory.act("forget", {"id": key, "reason": text})
                report.append({"action": "archive_personal", "file": path, "before": before, "reason": text})
                changed.append(key)
                continue
            require(engine.norm(row["text"]) != engine.norm(text), "Correction must change the claim")
            candidate = {"id": key, "title": row["title"], "text": text, "source": "user", "confidence": "high"}
            # A generated heading can itself contain the obsolete claim.
            if row["title"] == engine.short_title(row["text"])[:80]:
                candidate["title"] = engine.short_title(text)[:80]
            for other in memory.rows[path]:
                if other is not row and engine.active(other):
                    require(quality.signature(candidate) != quality.signature(other)
                            and not quality.compare(engine, {**candidate, "kind": row["kind"]}, other),
                            "Correction overlaps another current claim. Resolve that claim first.")
            changed.append(memory.act("supersede", candidate))
            report.append({"action": "correct_personal", "file": path, "before": before,
                           "after": {"text": text, "title": candidate["title"]}})
            continue

        fields = ("op", "about", "text", "title")
        engine.options(edit, fields, fields)
        group, kind = CATEGORIES[op]
        about, title = engine.slug(edit["about"]), checked(engine, edit["title"], 80)
        require(group != "core" or about == "self", "Profile must describe self")
        path = engine.soul(context) if group == "core" else engine.subject(group + "/" + about)
        item = {"group": group, "kind": kind, "about": about, "title": title,
                "text": text, "source": "user", "confidence": "high"}
        current_rows = [r for r in memory.rows.get(path, []) if engine.active(r)]
        duplicate = next((r for r in current_rows if quality.signature(item) == quality.signature(r)), None)
        if duplicate:
            require(duplicate["id"] in original, "Combine duplicate claims before review")
            report.append({"action": "unchanged", "id": duplicate["id"]})
            continue
        for row in current_rows:
            if engine.norm(title) == engine.norm(row["title"]) or quality.compare(engine, row, item):
                require(row["id"] in original, "Resolve conflicting staged claims first")
                raise engine.Refusal(f"Check the existing claim {row['id']}. Use /correct for a replacement.")
        changed.append(memory.add(item))
        report.append({"action": "add_personal", "file": path, "after": item})

    seen = set()
    for edit in connections:
        if edit["op"] == "unlink":
            engine.options(edit, ("op", "id"), ("op", "id"))
            key = edit["id"]
            row = next((r for r in pairs.values() if r["id"] == key), None)
            require(row is not None, "Expected a current connection in this project and context")
            pair = engine.endpoints(row)
            require(pair not in seen, "Repeated connection action")
            seen.add(pair)
            memory.act("forget", {"id": key, "reason": "Connection retired by user"})
            report.append({"action": "unlink", "id": key, "endpoints": list(pair)})
            changed.append(key)
        else:
            fields = ("op", "id", "other")
            engine.options(edit, fields, fields)
            a, b = edit["id"], edit["other"]
            left, right = current(a)[1], current(b)[1]
            pair = tuple(sorted((a, b)))
            require(a != b and pair not in seen, "Expected a distinct pair, once per checkpoint")
            seen.add(pair)
            if pair in pairs:
                report.append({"action": "unchanged", "id": pairs[pair]["id"]})
                continue
            changed.append(memory.connect(project, a, b))
            report.append({"action": "link", "left": plain(left), "right": plain(right)})
    return report, changed


def health(engine, records, current, findings, pressure, dormant):
    counts = {
        "active": len(current),
        "uncertain": sum(r["confidence"] == "low" for r in current.values()),
        "aging": sum(quality.aging(engine, r) for r in current.values()),
        "stale": sum(r["status"] == "stale" for r in records.values()),
        "duplicate_pairs": findings["duplicate"], "conflict_pairs": findings["conflict"],
        "inactive_links": dormant, "near_limit": pressure,
    }
    lines = [
        "Primary project, selected profile and shared subjects",
        f"Active {len(current)} · uncertain {counts['uncertain']} · aging {counts['aging']} · stale {counts['stale']}",
        f"Possible conflicts {findings['conflict']} · duplicate pairs {findings['duplicate']}",
        f"Inactive links {dormant} (/links) · files at or above 80% of budget {pressure}",
        "Use /audit for project findings and /recall for individual subjects.",
    ]
    return {"mode": "health", "status": "found", "counts": counts, "evidence": [], "answer": "\n".join(lines)}


def lookup(engine, root, project, context, mode, query, page):
    """Called under the host's shared lock. Load no archives, sessions or unrelated projects."""
    engine.require(mode in MODES, "Unknown memory view")
    if mode in ("connections", "timeline"):
        engine.require(isinstance(query, str) and re.fullmatch(engine.ID, query), "Supply one current record ID")
    if mode == "recall":
        query = engine.clean(query)
        engine.require(not extraction.SENSITIVE.search(query), "Omit sensitive search terms")
    records, paths, current = {}, {}, {}
    findings = defaultdict(int)
    pressure = dormant = 0
    conflicts = set()
    profile_only = mode == "recall" and engine.norm(query) in ("me", "myself", "my profile")
    files = (engine.soul(context),) if profile_only else engine.available(root, history=False, context=context)
    for path in files:
        if not engine.endpoint_in_scope(path, context, project):
            continue
        raw = engine.read(root, path)
        title, rows = engine.parse(path, raw)
        if mode == "health":
            limit = 400 if path == engine.soul(context) else BUDGET
            if engine.size(engine.visible(rows)) >= limit * 4 // 5:
                pressure += not engine.is_paged(raw, title, rows)
        for row in rows:
            key = row["id"]
            engine.require(key not in records, "Duplicate ID in memory scope")
            paths[key], records[key] = path, row
            if engine.active(row):
                current[key] = row
        for left, right, (kind, _) in quality.issues(engine, [r for r in rows if engine.active(r)]):
            findings[kind] += 1
            if kind == "conflict":
                conflicts.update((left["id"], right["id"]))

    graph = defaultdict(dict)
    entries = []
    link_file = engine.links(context, project)
    edges = [] if profile_only or mode == "timeline" else engine.parse(
        link_file, engine.read(root, link_file, "# Connections\n"))[1]
    for edge in edges:
        if not engine.active(edge):
            continue
        a, b = engine.endpoints(edge)
        key = edge["id"]
        engine.require(key not in records, "Duplicate connection ID")
        records[key] = edge
        live = a in current and b in current
        dormant += not live
        if live:
            graph[a][b] = graph[b][a] = key
        if mode == "links":
            label = (f"{current[a]['title']} [{a}] ↔ {current[b]['title']} [{b}]" if live
                     else "Inactive endpoint. Review or unlink this connection.")
            entries.append({"kind": "linked" if live else "inactive", "line": f"[{key}] {label}",
                            "ids": [key, a, b] if live else [key]})

    if mode == "health":
        engine.require(page == 1 and not query, "Use health without arguments")
        return health(engine, records, current, findings, pressure, dormant)

    def add(key, kind, label, refs=()):
        row = records[key]
        flags = [row["source"], row["updated"]]
        if row["confidence"] == "low":
            flags.append("uncertain")
        if key in conflicts:
            flags.append("possible conflict")
        if quality.aging(engine, row):
            flags.append("check freshness")
        line = (f"{label} · {paths[key]} [{key}] · {', '.join(flags)}\n"
                f"  {row['title']} — {' '.join(row['text'].split())}")
        entries.append({"kind": kind, "line": line, "ids": [key, *refs]})

    if mode == "recall":
        first, _, rest = query.partition(" ")
        subject = None
        if profile_only:
            subject, query = engine.soul(context), ""
        elif first.startswith(("people/", "knowledge/", "workflows/")):
            subject, query = engine.subject(first), rest
        normalized = re.sub(r"['’]s\b", "", query.casefold())
        terms = set(re.findall(r"\w+", normalized)) - STOP - quality.COMMON
        engine.require(subject or terms, "Give a distinctive subject or search term")
        hits = []
        for key, row in current.items():
            if subject and paths[key] != subject:
                continue
            scored = quality.search_score({**row, "title": row["about"] + " " + row["title"]}, terms)
            if scored[0] == len(terms) or terms == {key}:
                exact = engine.norm(normalized) in (row["about"], engine.norm(row["title"]))
                reliable = key not in conflicts and not quality.aging(engine, row)
                confidence = {"high": 2, "medium": 1, "low": 0}[row["confidence"]]
                rank = (key in terms, exact, *scored, reliable, confidence,
                        max(row["updated"], row["last_read"]), row["updated"], key)
                hits.append((rank, key))
        ordered = [key for _, key in sorted(hits, reverse=True)]
        included = set(ordered)
        for key in ordered:
            add(key, "match", "Match")
        if not profile_only:
            for key in ordered:
                for other, edge in graph[key].items():
                    if other not in included:
                        included.add(other)
                        add(other, "linked", f"Linked to [{key}] via [{edge}]", (key, edge))
    elif mode == "connections" and query in current:
        add(query, "origin", "Selected")
        for other, edge in graph[query].items():
            add(other, "linked", f"Confirmed [{edge}]", (edge, query))
        for key, row in current.items():
            if key == query or key in graph[query]:
                continue
            match = quality.related(engine, current[query], row)
            if match and match[0] in ("source", "overlap"):
                add(key, "suggested", f"Possible link · {match[1]}", (query,))
    elif mode == "timeline" and query in current:
        key, seen = query, set()
        while key:
            engine.require(key not in seen, "History cycle")
            seen.add(key)
            add(key, "current" if key == query else "superseded", "Current" if key == query else "Superseded")
            prior = records[key].get("supersedes")
            if not prior:
                break
            row = records.get(prior)
            if not row or row["status"] != "superseded" or row["source"] == "ai-suggested":
                entries.append({"kind": "gap", "line": "Earlier record unavailable in active files.", "ids": []})
                break
            engine.require(paths[prior] == paths[key] and row.get("superseded_by") == key,
                           "Broken history link")
            key = prior

    budget = 1000 if mode == "timeline" else BUDGET
    pages, used = [[]], 0
    for entry in entries:
        cost = engine.size(entry["line"]) + 1
        engine.require(cost <= budget - 85, "Record exceeds display budget")
        if used + cost > budget - 85 or len(pages[-1]) == 8:
            pages.append([])
            used = 0
        pages[-1].append(entry)
        used += cost
    engine.require(type(page) is int and 1 <= page <= len(pages), "Unknown memory page")
    selected = pages[page - 1]
    lines = [item["line"] for item in selected]
    if page < len(pages):
        lines.append(f"More results available. Repeat with --page {page + 1}.")
    ids = dict.fromkeys(key for item in selected for key in item["ids"])
    evidence = [{k: records[key][k] for k in ("id", "source", "confidence", "updated", "status")} for key in ids]
    return {"status": "found" if selected else "not_stored", "items": selected, "mode": mode,
            "page": page, "pages": len(pages), "omitted": len(entries) - len(selected), "evidence": evidence,
            "answer": "\n".join(lines) or "No matching memory stored in this scope."}
