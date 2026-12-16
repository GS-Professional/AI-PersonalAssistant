# Plan a project from saved tasks

Use `/next` when you want one recommendation. Use `/plan` to see what is ready, scheduled for later, waiting for another task, explicitly blocked or in need of verification. Both commands run locally against the session's saved revision, even if you enabled a model provider. They make no edits.

## Example handoff

Suppose the Atlas project has three tasks. Release depends on Parser. Parser depends on Fixtures. Release has high priority. The assistant can suggest useful work while Release is still waiting.

> **Suggested next · Fixtures [m_ab12cd]** — Collect samples.
>
> normal priority, needed for Release [m_gh56ij] (high priority), 2 tasks depend on it

These IDs are fictional. In a [disposable session](session.md#try-a-fictional-handoff) with an empty project, stage these user statements.

```text
/note Task: Fixtures — Collect samples.
/note Task: Parser — Check quotes.
/note Task: Release — Build archive.
/review
```

Inspect the preview and use `/save` with terminal approval to commit the tasks. Run `/plan` for their current IDs. Substitute those IDs for the placeholders below. The first ID on each dependency line names the task that must wait.

```text
/depends PARSER_ID FIXTURES_ID
/depends RELEASE_ID PARSER_ID
/priority RELEASE_ID high
/notes
/review
```

The preview shows each task's previous and proposed settings. After approval, `/next` should suggest Fixtures. When the work is actually complete, stage `/note Fixtures are done.`, review and save. A fresh session should now suggest Parser and cite the new completion record. Reopening Fixtures makes Parser wait again.

## Commands

| Session input | Behavior |
| --- | --- |
| `/plan` or “Show my project plan” | Return the first page of unfinished tasks and recorded project context. |
| `/plan 2` | Continue through the saved plan. The answer is limited to eight entries and 2,000 UTF-8 bytes per page. |
| `/next` or “What should I work on next?” | Suggest the first ready task. When none is ready, show a reason or recorded context if available. |
| `/due ID YYYY-MM-DD` | Stage a deadline for [daily planning](daily.md). Use `none` to clear it. |
| `/priority ID high` | Stage a priority of `high`, `normal` or `low`. The default is `normal`. |
| `/depends ID A B` | Replace the entire prerequisite list. Each ID must be a current task in this project. Up to eight distinct prerequisites are allowed. |
| `/depends ID none` | Stage removal of all prerequisites for ID. |
| `/unplan ID` | Cancel pending settings for that ID. Saved settings stay in place. |
| `/notes` | Inspect pending notes, task settings and question resolutions. |
| `/discard` | Clear all pending changes. |
| `/reload` | Read the latest revision and clear staged ID-based edits. Recheck IDs before staging again. |

The graph is checked as a whole at review time. A circular dependency, self-reference, repeated prerequisite or unknown task prevents the checkpoint. Correct the staged settings and review again. Save a new task or a change in its state before editing that same task's planning settings. Other notes and task settings may share one checkpoint. Planning commands never go to a note classifier.

## How a recommendation is chosen

1. Use confirmed active records in the selected project. Tasks with conflicting states or low confidence need verification. A missing, archived, stale or uncertain prerequisite cannot establish completion.
2. A task is ready when its state is open and all recorded prerequisites are reliably done. A future [recurring task](daily.md#recurring-tasks) stays scheduled until its due date. Repeating tasks cannot be prerequisites. Explicitly blocked tasks stay blocked until a new statement changes their state. General blockers and next actions are shown separately because they have no task links.
3. A prerequisite inherits the highest priority of open waiting work that depends on it, including indirect dependencies. Explicit blocks and uncertain tasks stop this propagation. The stored priority stays unchanged.
4. Rank overdue and due-today work first by earliest effective deadline. Then consider effective priority, upcoming deadline, the number of distinct tasks it supports, its own priority, oldest update, title and ID. A shared dependency counts each downstream task once.
5. Show record IDs behind each recommendation. Surface tasks unchanged for at least 30 days by showing the last update date. Show the count of unresolved project questions. Use `/questions` to read them.

The compact index includes the number of open and blocked tasks when the project fits in the map. A plan reads the selected project directly, even if the map omits it. The index counts recorded states. A plan separately flags uncertain records, including uncertain completions. Only explicitly saved dates count. There are no background reminders or automatic completions. A recommendation is advisory.

## Host interface

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work next
python3 assistant.py --root "$VAULT" --project atlas --context work plan --page 1
```

A response includes counts, ranked items, current evidence, the revision and pagination details. For a [reviewed checkpoint](assistant.md#review-a-session-checkpoint), a trusted host may include a top-level `planning` list of up to 24 edits. This fragment can accompany an empty `events` list.

```json
{
  "planning": [
    {"id": "m_ef34gh", "depends_on": ["m_ab12cd"]},
    {"id": "m_gh56ij", "priority": "high", "depends_on": ["m_ef34gh"]}
  ]
}
```

Omitted settings stay unchanged. An empty `depends_on` list clears prerequisites. Each task may appear once in the edit list. A successful save returns the affected IDs in `records`. The same revision, digest and human approval rules apply as for notes.

## Storage and compatibility

Planning uses optional Markdown metadata on project task blocks. The current record ID is always the edit handle. A successor retains its predecessor's logical `task_id`, priority, due date and prerequisites. Stored `depends_on` values use space-separated logical IDs. Retrieval resolves them to current records without opening archived text. Archiving the current prerequisite leaves a visible gap until the user clears or replaces the link. Reusing the same title cannot silently satisfy that link.

Existing tasks with no planning metadata start at normal priority with no prerequisites. Use the current `mem` executable for all clients before writing planning fields. Older copies reject unknown fields. No installed copy is changed automatically. If an older index lacks the unfinished count, regenerate it with the current `mem index` after reviewing the folder.

[Planning tests](../tests/test_planning.py) cover transitions, archival, conflicts, approval, stale IDs and project isolation.
