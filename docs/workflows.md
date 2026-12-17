# From a project goal to a work session

Use this guide with a fictional project in a disposable folder. All commands run from the trusted source checkout. The assistant runs offline by default.

## Start a project

```sh
DEMO=$(mktemp -d)
VAULT="$DEMO/memory"
python3 mem init "$VAULT"
python3 agent.py --root "$VAULT" --project atlas --context work
```

At the prompt, stage the goal and a decision. Review the preview and type `SAVE` only at the separate terminal confirmation.

```text
/note Our goal is offline reading.
/note We chose TSV for exports because titles can contain commas.
/review
/save
```

Next, stage a connected plan. This set of three tasks gets its own review and one Git commit.

```text
/step fixture 15 | Sample data | Prepare a small offline example.
/step writer 25 fixture | Exports | Write the TSV export routine.
/step tests 20 writer | Round trip | Verify every exported field.
/notes
/review
/save
```

A step consists of a temporary label, a whole number of minutes, optional prerequisite labels or current IDs, a title and a description. Separate the final two fields with vertical bars. References can point forward within the plan. Labels disappear after the save. The records get permanent IDs.

Check the order and dependencies in the preview. `/undo-step` removes the last step. `/steps none` clears just the plan. `/discard` clears all staged edits. An explicit reload clears staged steps because references can become outdated. Review notes and step batches separately.

## Resume in a fresh chat

Close the first session with `/quit`. Run the same `agent.py` command in the same shell and enter the following.

```text
load memory
/brief
/prepare Exports
/trace Exports
/schedule 45
```

| Request | What to expect |
| --- | --- |
| `load memory` | The selected profile, scope, full revision, staging count and first page of the primary project brief. Pending edits remain separate. |
| `Brief me on Atlas` | The goal, progress, explicit next action, suggested ready task, blockers, outstanding commitments, decisions and completed tasks when recorded. No transcript is required. |
| `Prepare me for Exports` | The task, Sample data as a direct prerequisite, and the TSV decision as a possible match. Keyword overlap can be misleading. |
| `/trace Exports` | The saved prerequisite chain and why work is waiting. Use `/impact Exports` to see downstream tasks. |
| `Plan my next 45 minutes` | A 15-minute sample followed conditionally by the 25-minute export task. Five minutes remain. The 20-minute check cannot fit. |

Use `--page 2` on `/brief`, `/prepare TITLE` or `/schedule MINUTES` when the response offers more pages. Keep the same revision. A brief covers the primary project. Scheduling can span additional projects named by the host with `--include-project NAME`. Only the primary project accepts edits.

### Adjust and complete work

```text
Estimate Round trip at 15 minutes
/review
/save
/schedule 60
Mark Sample data done
/review
/save
/brief
```

Use `/estimate ID 15` to target a current task by ID or `/estimate ID none` to clear the estimate. Estimates are whole minutes from 1 to 1,440. A repeating task keeps its duration when it advances. The engine preserves earlier versions and includes changed estimates in [session history](session.md#session-history).

### How a schedule is built

1. Start with current project tasks. Exclude completed tasks, manually blocked work, uncertain states and future recurring occurrences. Treat missing or uncertain prerequisites as reasons to verify.
2. Consider ready tasks in order of urgent deadlines, effective priority, future deadlines and downstream work, using deterministic tie breakers. Priority and due dates can come from dependent tasks. The separate `/today` view also considers linked personal goals.
3. Place the first complete task that fits. Leave tasks without an estimate or enough time out of the schedule. Show counts for the deferred work.
4. Consider waiting tasks only after all prerequisites are already complete or appear earlier in this projection. A conditional block lists the IDs that must succeed first.

The result is a suggested sequence with minute offsets. It assumes uninterrupted time, uses your estimates and makes no claim of optimality. It does not inspect an external calendar or mark anything complete. If a task overruns, fails or remains blocked, check the current state and request a new schedule.

## Use a host or another AI

A host can read these structured results without an interactive terminal.

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work brief
python3 assistant.py --root "$VAULT" --project atlas --context work schedule 45
python3 handoff.py --root "$VAULT" --project atlas --context work export --task Exports --json
```

For an attachment, use `bundle --task Exports` in the [transfer workflow](continuity.md#share-one-project). Specify an exact title or current task ID. The primary task comes first, followed by direct prerequisites and up to four current facts or decisions with overlapping terms. The view does not expand personal links or expose profiles, archived claims, other projects or the inbox. Check all pages and review every line before sharing. For a narrower selection, use repeated `--id` options instead. Task selection cannot be combined with `--id` or `--since`.

### Return a proposed plan

A chat with only project files can propose a new plan without running the assistant. Use a separate `project-plan-v1` object. The following example is for a fresh project with no conflicting task titles. Replace the revision with the full revision from the current handoff.

```json
{
  "format": "project-plan-v1",
  "project": "atlas",
  "context": "work",
  "revision": "COPY_FULL_REVISION",
  "steps": [
    {"ref": "reader", "title": "Reader", "text": "Read a local sample.", "minutes": 20},
    {"ref": "validate", "title": "Validation", "text": "Compare field counts.",
     "after": ["reader"], "minutes": 15, "priority": "high"}
  ]
}
```

| Field | Contract |
| --- | --- |
| `ref` | Unique lowercase letters, digits and single separating hyphens, up to 64 characters. |
| `title` and `text` | A new task title up to 80 characters and one short description up to 54 words. Keep both concise to fit the record budget. |
| `after` | Optional list of up to eight distinct labels or current IDs in this project. Cycles, references to other projects and recurring prerequisites are refused. |
| `minutes` and `priority` | Optional duration in whole minutes and `high`, `normal` or `low` priority. Omit unknown durations. |
| `due`, `followup`, `repeat` | Optional ISO dates and a cadence of `daily`, `weekly` or `monthly`. Recurrence requires the first due date. |

Save only the JSON in a private file outside both repositories and set `PLAN` to its path. Review it before considering approval.

```sh
python3 handoff.py --root "$VAULT" --project atlas --context work review < "$PLAN"
```

For a plan you accept, run the following. Read the regenerated local preview and type `SAVE` at the trusted prompt to commit.

```sh
python3 handoff.py --root "$VAULT" --project atlas --context work confirm < "$PLAN"
```

A plan may introduce one to 24 new open tasks in a single project. It cannot modify existing tasks, mark work complete or authorize itself. Approval records the tasks as user-confirmed. A changed revision invalidates the packet. Recheck the plan against a fresh handoff. For decisions, progress and other confirmed claims, use the separate [notes workflow](portability.md).

See also [assistant tools over MCP](portability.md#optional-assistant-tools) and [local calendar export](calendar.md).
