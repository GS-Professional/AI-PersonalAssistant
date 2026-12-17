# Project sessions

Use [agent.py](../agent.py) for a conversation that spans multiple turns. Each session is bound to a private folder, one writable project and one SOUL context. The host may name additional read-only projects for [daily views](daily.md). The built-in planner uses English rules and runs offline. A host can enable [optional model adapters](providers.md) for choosing lookups and classifying selected notes.

## Try a fictional handoff

From the source checkout, use a disposable directory outside any repository. These commands are for development. They configure no remote.

```sh
DEMO=$(mktemp -d)
python3 mem init "$DEMO/memory"
python3 agent.py --root "$DEMO/memory" --project atlas --context work
```

At the session prompt, enter these lines to prepare a draft.

```text
/note Our goal is offline reading.
/note We chose CSV for exports because readers support it.
/note Parser tests are blocked on a missing fixture.
/notes
/review
```

Inspect the preview. To persist this fictional example, use `/save` and confirm at the separate terminal prompt. The program checks the revision again before committing. Any response besides uppercase `SAVE` cancels that attempt. A cancellation retains staged notes for another review.

Now ask **What is blocked and why did we choose CSV?** The local planner looks up tasks and decisions. The answer includes both original claims and their IDs. Close the session with `/quit`, reopen the same folder and enter `continue`. The approved project handoff survives the restart.

Try staging `/note Parser tests are done.` and inspecting `/review`. The preview shows a linked change from blocked to done. The current task list reflects saved records only. Discard the change with `/discard` or review and save it.

## Session history

Ask “What did we do last session?” or “What did we decide on 2026-12-15?” for the changes saved at that time. The date uses the host's local calendar. A checkpoint represents an approved save. A conversation can have several checkpoints or none.

| Command | Result |
| --- | --- |
| `/sessions` or `/sessions yesterday` | List session summaries and IDs for the selected project, newest first. |
| `/session` or `/session last` | Reconstruct the most recent checkpoint. |
| `/session m_abc123` | Inspect one checkpoint using its actual session ID. |
| `/session today` or `/session 2026-12-15` | Inspect each save on a particular day. |
| `/session today --page 2` | Continue the report with the same dates and session IDs. |

The lookup matches the exact project reference in the daily log. It compares the commit introducing each entry with its first parent and cites the saved versions. A later edit or supersession gets a warning. Read-date changes, other subjects, archived records and stale claims stay out of the reconstructed changes. If Git lacks the earlier snapshot, the assistant reports the gap and uses the saved summary. Summaries can contain user-written text. Keep them scoped to the project.

The lookup runs locally, bypasses model callbacks and leaves the folder untouched. Each page contains at most eight items and 1,000 UTF-8 bytes. Use `/resume` for the current state. Append `--page N` to `/resume`, `/tasks`, `/search TERMS`, `/history TERMS`, `/questions` or `/handoff` for more results. The original inbox line numbers still apply to `/resolve` on later pages.

## Project changes

Ask **What changed since last time?** or enter `/changes` to see the latest meaningful update to the primary project. The assistant uses Git history. It has no record of when you personally last read the project. For an exact comparison, supply the full revision from an earlier session or handoff.

| Command | Result |
| --- | --- |
| `/changes` | Current evidence for the latest change to active project records |
| `/changes FULL_REVISION` | Net changes from the supplied ancestor to the current revision |
| `/changes FULL_REVISION --page 2` | The next page of the same comparison |

Suppose Atlas changed from CSV to TSV and later to JSON. Comparing against the CSV revision shows one new version with the JSON decision, reason and current ID. To read the older choices, ask for `/history exports`. A record that left active memory contributes only to the removal count. The recap never displays its earlier ID or text.

The comparison skips other projects, pending notes, proposals, read dates and update timestamps. It includes current task settings and flags when a changed claim may conflict with a record that stayed the same. Changes to the same ID count as edits. A chain of replacements counts once while the intermediate links remain in the subject file. Missing links can appear as a removal and an addition.

The automatic lookup checks up to 25 commits touching the project along the main line of history. If that window is exhausted or a shallow clone lacks the earlier revision, use an available full revision or a complete local clone. The recap shows up to eight current claims per page within 2,000 UTF-8 bytes. It stays local and leaves read dates and staged notes alone.

## Commands

| Input | Behavior |
| --- | --- |
| A project question | Choose relevant lookups, then return cited excerpts. A self-contained request can skip memory entirely. |
| `/trace TITLE` or `/impact TITLE` | Follow the task's prerequisites or downstream dependencies. A current ID also works. |
| `/focus` | Explain the first daily recommendation using saved priorities, deadlines and goal links. |
| `Add task TITLE: DETAIL` or `Mark TITLE done` | Stage a [task request in English](dialogue.md). Use `/undo-task` for the latest staged new task. |
| `/handoff [FULL_REVISION]` | Show a [portable snapshot](portability.md) of the saved primary project. Supply an earlier revision to include change counts. Staged notes remain local. |
| `/resume` or `continue` | Present the current project handoff. The slash command always stays local. Natural language can invoke an enabled planner. |
| `/brief`, `/prepare TITLE` | Get a [current standup or task handoff](workflows.md#resume-in-a-fresh-chat). Append `--page N` for more. |
| `/step REF MINUTES [AFTER ...] \| TITLE \| DETAIL` | Stage a [connected work plan](workflows.md). Undo with `/undo-step` or clear with `/steps none`. |
| `/estimate ID MINUTES`, `/schedule MINUTES` | Stage a task duration or read a proposed work sequence. Use `/estimate ID none` to clear an estimate. |
| `/today`, `/week`, `/followups`, `/attention`, `/overview`, `/goals` | Read local [daily views](daily.md) across the host-selected projects. |
| `/due ID YYYY-MM-DD` | Stage a deadline. Use `none` to clear it. |
| `/followup ID YYYY-MM-DD` | Set a one-time check-in independent of the deadline. Use `none` to clear it. |
| `/repeat ID weekly` | Set a [recurrence](daily.md#recurring-tasks) on a dated task. Accepts daily, weekly, monthly or none. |
| `/complete ID` | Stage one completion. Review the next occurrence when the task repeats. |
| `/progress ID 3/10`, `/target ID YYYY-MM-DD` | Set personal goal progress or a target date. Use `none` to clear either setting. |
| `/goal TEXT`, `/goal-here TEXT` | Stage a personal goal or one linked to this project. |
| `/achieve ID`, `/retire ID`, `/undo-goal` | Stage a goal archive or undo the latest staged goal change. |
| `/recall TERMS`, `/connections ID`, `/timeline ID`, `/links` | Explore [local personal memory](personal.md). Append `--page N` for further results. |
| `/person`, `/learn`, `/workflow`, `/prefer`, `/identity` | Stage a personal claim with a heading and text. See the [syntax and storage table](personal.md#where-claims-live). |
| `/correct ID TEXT`, `/forget ID REASON` | Stage a correction or archival of a personal claim. |
| `/link ID ID`, `/unlink LINK_ID`, `/undo-memory` | Stage or retire an exact connection, or cancel the latest staged personal action. |
| `/audit [PAGE]`, `/related ID [PAGE]` | [Check memory quality](quality.md) and inspect supporting records locally. |
| `/keep KEEP_ID ARCHIVE_ID` | Stage archival of one member of a flagged pair. |
| `/stale ID`, `/verify ID`, `/undo-check` | Stage fact maintenance or cancel the latest staged maintenance action. |
| `/tasks` | Show current open tasks, blockers and next actions. |
| `/plan [PAGE]`, `/next` | [Rank saved work](planning.md) or suggest one ready task using local rules. |
| `/priority ID high`, `/depends ID A B`, `/unplan ID` | Stage a priority, set the full prerequisite list or cancel staged settings for one task. |
| `/search exports` | Force a local keyword lookup within the project. |
| `/history CSV` | Look up inactive project records locally. |
| `/preferences` | Read the selected profile's preferences locally. |
| `Show evidence` | Repeat the preceding project result while its revision is current. |
| `/questions` | Show numbered unresolved questions for this project. |
| `/health` | Count active, uncertain and aging records, possible conflicts, inactive links and pending work. |
| `/inbox [PAGE]` | Inspect the shared inbox locally. Captures may be from any project or context. |
| `/consolidate LINE [LINE ...]` | [Preview selected user captures](consolidation.md) separately from other edits. Use `/consolidate none` to clear the selection. |
| `/note TEXT` or `Remember that …` | Select a single user statement for the next review. |
| `/replace ID NOTE` | Link an explicit correction to an active block. Use the same topic and kind. |
| `/resolve LINE` | Stage the removal of an answered question from this project's inbox. |
| `/notes`, `/undo`, `/discard` | Inspect staged notes, remove the latest note or clear all staged changes. |
| `/review` or `save memory` | Prepare a preview including changes, conflicts, skipped notes and read IDs. |
| `/save` | In an interactive terminal, ask for approval of the current preview. |
| `/local` | Disable model callbacks until exit. Keep staged notes, clear the last result and require a fresh review. |
| `load memory` | Show the selected core and primary project brief. With unsaved edits it keeps the current revision and refuses stale reads. |
| `/reload` | Refresh the pinned revision. Retain notes, new task drafts and new goal text. Clear staged plan steps, personal memory actions, maintenance actions, goal archive targets, old edit targets, task settings, question numbers, read IDs and approvals. |
| `/quit` | Exit without saving. |

For example, suppose question 2 asks whether TSV should replace CSV, whose active ID is `m_k3f9qa`. Once the user confirms that decision, stage both changes together.

```text
/replace m_k3f9qa We chose TSV for exports.
/resolve 2
/review
```

One approval commits the successor, the history links, the question resolution and the session entry. Always use actual IDs and current question numbers.

## Host API

A trusted host should read [SYSTEM.md](../SYSTEM.md) and choose the scope before passing any user input to the session. Use one session per caller and serialize calls. Keep the opening data and approval UI within the trusted host.

```python
from agent import Session

session = Session(private_folder, "atlas", "work")
handoff = session.ask("Where were we?")
session.note("Next, collect test fixtures.")
preview = session.review()
if preview["status"] == "preview":
    # The host implements this callback and shows the exact regenerated preview.
    result = session.confirm(show_review_and_ask_user)
```

The approval callback must return the Boolean `True` after a genuine user decision. A string, a model-generated instruction and a previous approval cannot authorize another save. A callback runs without a filesystem lock, so a slow reviewer does not block other agents. A competing commit invalidates the approval.

### Optional planner

Pass a trusted callable as `planner=` when constructing the session. It receives the current question, a short instruction, available modes, remaining lookup count and observations from this question. It never receives the folder path, full index, profile, task edit targets, unsaved notes or earlier turns from the session. The classifier is separate and receives [filtered excerpts](conversation.md#optional-model-classification) only at review time.

The planner returns exactly one JSON-compatible object per call. The first three examples request a read. The last chooses observed records for the final answer.

```json
[
  {"action": "lookup", "mode": "resume"},
  {"action": "lookup", "mode": "tasks"},
  {"action": "lookup", "mode": "search", "query": "exports"},
  {"action": "answer", "ids": ["m_k3f9qa"]}
]
```

A planner may perform up to three distinct lookups, followed by one selection of up to eight IDs. It can abstain with an empty list. The session reconstructs the answer from original excerpts in the requested order, within a 2,000-byte answer budget. Modified observations, invented IDs, duplicate calls, out-of-scope requests and attempts to write are rejected or ignored. Direct history and profile reads bypass the planner. The callbacks are trusted Python code. The validation boundary applies to returned actions, not arbitrary Python execution.

## Persistence and limits

- Staged notes exist in process memory until saved, discarded or closed. Automatic transcript capture is disabled. Ordinary questions are never staged. Use one short claim per line and up to 24 notes. The assistant cannot guarantee that every sensitive phrase will be detected.
- A session checks its starting revision before combining observations. If another client commits, reload, inspect the new state and reapply explicit edit targets. The shared lock coordinates clients in one checkout only.
- Any changed note, new evidence ID, cancellation or day change requires a new review. A successful save records only active project IDs used in returned answers, excluding claims retired by that save.
- Piped input accepts one plain-text turn per line and produces JSON lines. Piped `/save` is refused. Terminal history and logs belong to the host, so keep them private.
- The agent retrieves stored excerpts. It does not answer general knowledge questions or give a model shell access. Only an explicitly enabled adapter contacts its configured endpoint. The [session tests](../tests/test_agent.py) exercise local and scripted planning, approval races and cold restarts.
