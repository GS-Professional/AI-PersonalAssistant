# Plan a day across projects

A daily briefing answers three questions. What can I start today? Which commitments need attention? Which personal goals does this work support?

The briefing is local and read-only. It uses saved records from one Git revision and the host's local calendar date. It does not estimate free time, change a task, send notifications or contact a model.

## Choose the scope

The selected project is the only project the session can edit. The host can include up to 15 additional projects for daily views. Retain the same scope for the session. Use the [fictional project walkthrough](session.md#try-a-fictional-handoff) for a disposable example.

```sh
python3 agent.py --root "$VAULT" --project atlas --context work \
  --include-project boreal --briefing
```

This session can review Atlas edits and work-context goals. It can read Boreal in the daily views. To edit Boreal, open a session with Boreal as the primary project. Omitting `--include-project` limits the project list to Atlas. The optional `--briefing` prints the first page of `/today` at startup.

| Command | Result |
| --- | --- |
| `/today` or “Plan my day” | Up to three ready tasks, with project names, reasons and supporting block IDs. |
| `/attention` or “What needs attention?” | Overdue work, deadlines today, blockers, uncertain records, saved next actions, old tasks and unresolved question counts. |
| `/overview` or “Show my projects” | A row for each selected project, with task counts, open question count and its project goal when recorded. |
| `/goals` or “Show my goals” | Active personal goals in this context, including goals linked to selected projects. |

Append a page number when the answer offers a continuation, such as `/attention 2`. The response text has a 2,000-byte budget and a maximum of eight entries per page. Ranking considers every selected task before pagination. The shortlist deliberately stops at three. Use [project planning](planning.md) for the full task list in a specific project.

## How the shortlist works

Imagine a high-priority Atlas release due today. Parser tests must finish before the release. Boreal has one ready research task and another task explicitly blocked on sample data.

| View | Expected result |
| --- | --- |
| Today | Parser tests come first because the release depends on them. Research is also ready. |
| Attention | The release is due today and still waiting. Boreal's blocked work needs attention. |
| After the tests are confirmed done | The release becomes ready, provided its other prerequisites are complete. |

Only confirmed ready tasks qualify. An open dependency chain carries its earliest deadline and highest priority to prerequisites. This calculation leaves stored priorities and dates intact. Explicit blocks and uncertain records interrupt propagation. Work due today or overdue ranks first, earliest date first. Otherwise the assistant considers effective priority, upcoming deadline, an explicitly linked goal, number of downstream tasks, stored priority, oldest update and stable names and IDs. A linked goal is a tie-breaker. It never overrides a deadline or makes blocked work ready.

The attention list checks explicit due dates, not inherited deadlines. A task last updated at least 30 days ago gets a progress check. Unresolved questions appear as counts. Read their text in the corresponding project's `/questions` view. The assistant never infers completion from age or removes a commitment just because its deadline passed.

## Record a commitment or a personal goal

Use current IDs from `/plan` or `/goals`. Each operation is staged in memory. Inspect `/notes` and `/review`, then use `/save` with terminal approval. Daily views continue to show the last committed revision until the save succeeds.

| Input | Staged change |
| --- | --- |
| `/due ID 2027-02-15` | Set a task's date in the primary project. |
| `/due ID none` | Clear its date. |
| `/goal Learn to explain data structures clearly.` | Add a personal goal to the selected context. |
| `/goal-here Improve the offline reader.` | Link a new personal goal to the primary project. |
| `/achieve ID` or `/retire ID` | Archive a goal with the reason achieved or retired. Earlier commits remain available. |
| `/undo-goal` | Remove the last staged goal edit. |
| `/unplan ID` | Cancel pending task settings for that ID, including a staged due date. |

A due date follows the task across state changes. Confirmed completion removes the task from the daily views. Reopening it restores its previous date until explicitly changed. Dates have no time of day. Relative dates such as “tomorrow” are rejected.

Use `/goal` for a personal objective. A project statement like `/note Our goal is offline support.` still belongs to the project's shared record. Personal objectives live in the selected context's optional `GOALS.md`, separate from the startup SOUL and index. The session never passes goal edits or daily views to a provider. Ordinary questions and notes still follow the [provider permissions](providers.md) you selected. Keep sensitive information out of those inputs.

A reload clears stale task settings and goal archive targets. New goal text stays staged. Daily reads do not update last-read dates or enter a project checkpoint. Goal edits require the same explicit approval as other changes. A context is a selection within one person's folder. Anyone with full filesystem access can inspect the entire folder and its Git history.

## Host interface

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work today --include-project boreal
python3 assistant.py --root "$VAULT" --project atlas --context work attention --include-project boreal --page 1
```

A Python host can construct `Session(root, "atlas", "work", include_projects=["boreal"])`. Only the four daily views use this additional scope. Normal retrieval, model tools, task settings, question resolution and read IDs remain bound to the primary project.

For [structured checkpoints](assistant.md#review-a-session-checkpoint), include these optional fields alongside the required revision, project, context, summary and events. The example IDs are fictional.

```json
{
  "planning": [{"id": "m_ab12cd", "due": "2027-02-15"}],
  "goals": [
    {"op": "add", "text": "Improve offline support.", "project": "atlas"},
    {"op": "achieve", "id": "m_ef34gh"}
  ]
}
```

Use JSON `null` to clear a due date. Omit the project field for an unlinked personal goal. Up to 12 goal edits can share a checkpoint. Use a neutral summary because session summaries are shared. Keep actual goal text in its dedicated field. Run the current memory engine on all clients before using these fields. Older standalone copies reject unknown metadata and files.

[Daily planning tests](../tests/test_daily.py) use temporary repositories and synthetic records.
