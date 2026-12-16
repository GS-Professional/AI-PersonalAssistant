"""Project-local evidence checks. Similarity is a review hint, never authority to edit."""
from collections import defaultdict
from itertools import combinations
import re

COMMON = set("""a an the this that our your their we you i for with from to of in on by as and or
is are was were has have be can do does did will should would it use uses using chose decided
fact decision task open done blocked project goal progress next action""".split())
NEGATIVE = {"not", "never", "no"}
OPPOSITES = {"enabled": "disabled", "allowed": "forbidden", "required": "optional",
             "public": "private", "on": "off", "accepts": "rejects"}
AGE = 180
BUDGET = 2000
NUMERIC = r"(?<!\w)[+-]?\d+(?:[.,]\d+)*(?!\w)"
CHOICE = re.compile(r"^(?:we|i) (?:chose|selected|switched to|decided to use|settled on) "
                    r"(.{1,80}?) for (.{2,100}?)(?: because | so that | to |$)")


def stem(word):
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith(("ss", "is", "us")):
        return word[:-1]
    return word


def keywords(text):
    return {stem(w) for w in re.findall(r"[\w]+", text.casefold())
            if w not in COMMON and w not in NEGATIVE and len(w) >= 3 and not w.isdecimal()}


def search_score(row, terms):
    """Prefer full coverage over a single strong heading match. Retain exact spelling as a tie-break."""
    title = set(re.findall(r"\w+", row["title"].casefold()))
    body = set(re.findall(r"\w+", row["text"].casefold()))
    heading = {stem(w) for w in title}
    found = heading | {stem(w) for w in body}
    matches = {w for w in terms if stem(w) in found}
    if not matches:
        return (0, 0, 0, 0)
    return (len(matches), len(terms & title), len(terms & body), sum(stem(w) in heading for w in matches))


def body(row):
    text = row["text"].strip()
    # Only unwrap a matching structured label. Leave the actual claim untouched.
    label = r"^(?:fact|decision)(?: on)?[: ]+" + re.escape(row["title"]) + r"(?:\s+[-—]\s+|: )"
    return re.sub(label, "", text, flags=re.I).strip()


def eligible(engine, row):
    return row["kind"] in ("fact", "decision") and not engine.task_state(row) and row["title"] not in (
        "Goal", "Progress", "Blocker", "Next action")


def signature(row):
    text = " ".join(body(row).casefold().split()).rstrip(".!?")
    text = re.sub(r"\b(?:does|do|did)n['’]t\b", "not", text)
    text = re.sub(r"\b(?:does|do|did) not\b", "not", text)
    text = re.sub(r"\b(is|are|was|were)n['’]t\b", r"\1 not", text)
    return text


def compare(engine, left, right):
    """Return a possible collision only for closely matched sentence structures."""
    if left["kind"] != right["kind"] or not all(eligible(engine, r) for r in (left, right)):
        return None
    a, b = signature(left), signature(right)
    if not a or not b:
        return None
    if left["kind"] == "decision":
        first, second = CHOICE.match(a), CHOICE.match(b)
        if first and second and first[2] == second[2] and first[1] != second[1]:
            return "conflict", "different choices for the same purpose"
    shared = keywords(a) & keywords(b)
    title_overlap = keywords(left["title"]) & keywords(right["title"])
    if len(shared) < 2 and not (shared and title_overlap):
        return None
    if a == b:
        return "duplicate", "matching claim after label and punctuation normalization"
    # Numbered labels (e.g. "Item 1" and "Item 2") are often distinct entities.
    if len(shared) >= 2 and re.findall(NUMERIC, a) != re.findall(NUMERIC, b):
        labels = [re.findall(NUMERIC, row["title"]) for row in (left, right)]
        if labels[0] == labels[1] and re.sub(NUMERIC, "#", a) == re.sub(NUMERIC, "#", b):
            return "conflict", "different numbers in matching statements"
    x, y = a.split(), b.split()

    def positive(tokens):
        return [stem(t) for t in tokens if t not in NEGATIVE]

    if abs(sum(t in NEGATIVE for t in x) - sum(t in NEGATIVE for t in y)) == 1 and positive(x) == positive(y):
        return "conflict", "possible negation of the same statement"
    if len(x) == len(y):
        changes = [(u, v) for u, v in zip(x, y) if u != v]
        if len(changes) == 1:
            u, v = changes[0]
            if OPPOSITES.get(u) == v or OPPOSITES.get(v) == u:
                return "conflict", "opposite terms in matching statements"
    return None


def issues(engine, rows):
    groups = defaultdict(list)
    alternatives = {stem(k): stem(v) for k, v in OPPOSITES.items()}
    for row in rows:
        if eligible(engine, row):
            text = signature(row)
            tokens = re.sub(NUMERIC, "#", text).split()
            key = tuple(alternatives.get(stem(t), stem(t)) for t in tokens if t not in NEGATIVE)
            groups[row["kind"], key].append(row)
            if row["kind"] == "decision" and (choice := CHOICE.match(text)):
                groups["choice", choice[2]].append(row)
    seen = set()
    for group in groups.values():
        for a, b in combinations(group, 2):
            pair = (id(a), id(b))
            if pair not in seen and (result := compare(engine, a, b)):
                seen.add(pair)
                yield a, b, result


def aging(engine, row):
    return (row["kind"] == "fact" and not engine.task_state(row)
            and engine.age(max(row["last_read"], row["updated"])) > AGE)


def related(engine, origin, other):
    if engine.task_state(origin) and engine.task_state(other):
        if engine.task_key(other) in engine.dependencies(origin):
            return "requires", "recorded prerequisite"
        if engine.task_key(origin) in engine.dependencies(other):
            return "required_by", "depends on the selected task"
    collision = compare(engine, origin, other)
    if collision:
        return collision
    if origin.get("source_ref") and origin["source_ref"] == other.get("source_ref"):
        return "source", "same source reference"
    shared = sorted(keywords(origin["title"] + " " + origin["text"]) &
                    keywords(other["title"] + " " + other["text"]))
    if len(shared) >= 2:
        return "overlap", "shared terms · " + ", ".join(w[:32] for w in shared[:4])


def inspect(engine, rows, mode, key, page, questions):
    current = [r for r in rows if engine.active(r)]
    results = []
    origin = None
    if mode == "related":
        origin = next((r for r in current if r["id"] == key), None)
        engine.require(origin, "Expected a current ID in the selected project")
        for r in current:
            if r is not origin and (match := related(engine, origin, r)):
                results.append((*match, [r]))
    else:
        results.extend((*match, [a, b]) for a, b, match in issues(engine, current))
        for row in rows:
            if row["source"] == "ai-suggested":
                continue
            if row["status"] == "stale":
                results.append(("stale", "excluded from normal recall", [row]))
            elif engine.active(row):
                if aging(engine, row):
                    results.append(("aging", f"no confirmed use or update in over {AGE} days", [row]))
                elif row["confidence"] == "low":
                    results.append(("uncertain", "low confidence", [row]))
    order = ("conflict", "duplicate", "requires", "required_by", "source", "overlap", "stale", "aging", "uncertain")
    results.sort(key=lambda f: (order.index(f[0]), [r["id"] for r in f[2]]))
    if origin:
        header = f"Related to [{key}] · {len(results)} possible link{'s' if len(results) != 1 else ''}."
    else:
        header = f"Memory review · {len(results)} finding{'s' if len(results) != 1 else ''}. Check evidence before making changes."
        if questions:
            header += f" {questions} unresolved. See /questions."

    def excerpt(r):
        warning = "uncertain · " if r["confidence"] == "low" else ""
        return f"[{r['id']}] {warning}{r['title']} — {r['text']}"

    pages, used = [[]], 0
    for kind, why, evidence in results:
        label = "Possible " + kind if kind in ("conflict", "duplicate") else kind.capitalize()
        line = "\n".join([f"{label} · {why}", *(excerpt(r) for r in evidence)])
        size = engine.size(line) + 1
        limit = BUDGET - engine.size(header) - 75
        engine.require(size <= limit, "Finding exceeds display budget")
        if used + size > limit or len(pages[-1]) >= 8:
            pages.append([])
            used = 0
        pages[-1].append({"kind": kind, "reason": why, "line": line, "ids": [r["id"] for r in evidence]})
        used += size
    engine.require(type(page) is int and 1 <= page <= len(pages), "Unknown review page")
    selected = pages[page - 1]
    lines = [header, *(item["line"] for item in selected)]
    if page < len(pages):
        target = f"/related {key}" if origin else "/audit"
        lines.append(f"Continue with {target} {page + 1}.")
    ids = list(dict.fromkeys(i for item in selected for i in item["ids"]))
    if origin:
        ids.insert(0, key)
    lookup = {r["id"]: r for r in rows}
    return {"status": "found" if results or questions else "not_stored", "items": selected,
            "answer": "\n".join(lines), "page": page, "pages": len(pages), "total": len(results),
            "omitted": len(results) - len(selected), "questions": questions,
            "evidence": [{k: lookup[i][k] for k in ("id", "source", "confidence", "status", "updated")} for i in ids]}


def maintain(engine, memory, path, edits, retired):
    """Recheck every user choice against the loaded project. Only mutate the preview in RAM."""
    engine.require(isinstance(edits, list) and len(edits) <= 24, "Expected up to 24 maintenance actions")
    saved = {r["id"]: r for r in memory.rows.get(path, []) if r["source"] != "ai-suggested"}
    report, changed, touched, survivors = [], [], set(retired), set()
    for edit in edits:
        engine.options(edit, ("op", "id"), ("op", "id", "keep"))
        op, key = edit["op"], edit["id"]
        engine.require(isinstance(key, str) and key in saved and key not in touched and key not in survivors,
                       "Invalid project review target")
        touched.add(key)
        row = saved[key]
        before = dict(row)
        if op == "keep":
            keep = edit.get("keep")
            engine.require(isinstance(keep, str) and keep in saved and keep not in touched and
                           engine.active(row) and engine.active(saved[keep]), "Select two distinct current records")
            match = compare(engine, saved[keep], row)
            engine.require(match, "Only a flagged pair can be consolidated")
            survivors.add(keep)
            reason = f"Reviewed {match[0]}. Kept {keep}."
            memory.act("forget", {"id": key, "reason": reason})
            report.append({"action": "archive", "before": before, "keep": dict(saved[keep]),
                           "reason": reason, "finding": match[1]})
        else:
            engine.require("keep" not in edit and row["kind"] == "fact" and not engine.task_state(row),
                           "Expected a non-task project fact")
            if op == "stale":
                engine.require(engine.active(row) and aging(engine, row), "Only aging facts can be marked stale")
                memory.mark_stale(key)
            else:
                engine.require(op == "verify" and row["status"] == "stale", "Expected a stale fact to verify")
                memory.act("verify", {"id": key, "source": "user", "confidence": "high"})
            report.append({"action": op, "before": before, "after": dict(row)})
        changed.append(key)
    return report, changed


def check_restorations(engine, memory, edits):
    """Check the final snapshot, including claims introduced in this same checkpoint."""
    for edit in edits:
        if edit["op"] == "verify":
            path, row = memory.get(edit["id"])
            engine.require(not any(other is not row and engine.active(other) and compare(engine, row, other)
                                   for other in memory.rows[path]),
                           "Check competing active claims before restoring this fact")
