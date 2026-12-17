"""Small, explicit English grammar for local task turns. No execution or model calls."""
from datetime import date, timedelta
import re


DAYS = "monday tuesday wednesday thursday friday saturday sunday".split()
PRONOUNS = ("it", "that", "this task", "that task", "its")
READS = (
    ("impact", r"what (?:would|does|will) (?:finishing |completing )?(.+?) (?:unblock|unlock)"),
    ("impact", r"what depends on (.+)"),
    ("trace", r"(?:what(?:'s| is) blocking|what needs to happen before|tell me about task|show task) (.+)"),
    ("trace", r"why is (.+?) (?:blocked|waiting|next|scheduled)"),
    ("trace", r"what does (.+?) (?:need|depend on)"),
    ("trace", r"when is (.+?) due"),
)
EDITS = (
    ("complete", r"mark (.+?) (?:as )?(?:done|complete)"),
    ("complete", r"complete (.+)"),
    ("estimate", r"estimate (.+?) at ([0-9]{1,4}) (?:min|minutes?)"),
    ("priority", r"make (.+?) (high|normal|low) priority"),
    ("priority", r"set (?:the )?priority (?:of|for) (.+?) to (high|normal|low)"),
    ("due", r"(?:move|set) (?:the )?(?:deadline|due date) (?:of|for) (.+?) to (.+)"),
    ("due", r"(?:move|set) (its) (?:deadline|due date) to (.+)"),
    ("due", r"make (.+?) due (.+)"),
    ("followup", r"follow up on (.+?) (?:on )?(today|tomorrow|in .+? days?|\d{4}-\d{2}-\d{2}|[a-z]+day)"),
    ("repeat", r"repeat (.+?) (daily|weekly|monthly)"),
    ("depends", r"make (.+?) depend on (.+)"),
)
CLEAR = {"deadline": "due", "due date": "due", "follow-up": "followup", "recurrence": "repeat", "estimate": "estimate"}
ACTION = re.compile(r"(?:add|create) (?:a )?task\b|mark\b|complete\b|make .+ (?:priority|due |depend on )|repeat\b|follow up on\b"
                    r"|estimate\b|(?:set|move|clear) (?:the |its )?(?:deadline|due date|priority|follow-up|recurrence|estimate)\b", re.I)


def resolve_date(value, today):
    """A bare weekday is the next occurrence strictly after the host's local date."""
    base = date.fromisoformat(today)
    if value in DAYS:
        days = (DAYS.index(value) - base.weekday()) % 7 or 7
    elif value in ("today", "tomorrow"):
        days = int(value == "tomorrow")
    elif match := re.fullmatch(r"in ([1-9][0-9]{0,2}) days?", value):
        days = int(match[1])
    else:
        try:
            return value if date.fromisoformat(value).isoformat() == value else None
        except ValueError:
            return None
    return (base + timedelta(days=days)).isoformat()


def parse(text, today):
    """The result is a proposed operation, never a command string supplied by a model."""
    line = re.sub(r"^please +", "", text.strip(), flags=re.I)
    for mode, pattern in READS:
        if match := re.fullmatch(pattern, line.rstrip("?.!"), flags=re.I):
            return mode, match[1], None
    if not ACTION.match(line):
        return None
    if "?" in line or re.search(r"[\r\n;]|\b(?:and then|unless|maybe|perhaps|if|instead)\b", line, re.I):
        return "clarify", "", None
    if re.match(r"(?:add|create) (?:a )?task ", line, re.I):
        due = None
        suffix = re.search(r" (?:by|due) (.+?)\.?$", line, re.I)
        if suffix:
            due = resolve_date(suffix[1].lower(), today)
            if not due:
                return "date", "", None
            line = line[:suffix.start()]
        match = re.fullmatch(r"(?:add|create) (?:a )?task (?:to )?([^:\n]{1,80}?)(?:\s*:\s*(.+))?", line, re.I)
        if not match:
            return "clarify", "", None
        title = match[1].strip().rstrip(".")
        return "create", title, {"text": match[2] or title, **({"due": due} if due else {})}
    line = line.rstrip(".!")
    if match := re.fullmatch(r"clear (?:the )?(deadline|due date|follow-up|recurrence|estimate) for (.+)", line, re.I):
        return CLEAR[match[1].lower()], match[2], "none"
    for op, pattern in EDITS:
        if match := re.fullmatch(pattern, line, flags=re.I):
            target, *args = match.groups()
            value = args[0].lower() if args else None
            if op in ("due", "followup"):
                value = resolve_date(value, today)
                if not value:
                    return "date", "", None
            return op, target, value
    return "clarify", "", None
