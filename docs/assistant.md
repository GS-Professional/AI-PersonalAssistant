# Project assistant

`assistant.py` is a local command-line interface for a trusted host. It selects records, quotes stored text with IDs, tracks tasks and prepares session updates. It uses the sibling `mem` engine for parsing, validation, locking and commits. No model, network connection or provider account is required.

For multiple turns, the [agent session](session.md) keeps one revision, stages selected notes and coordinates a reviewed save. The commands below also work independently.

## Start a session

A host reads [SYSTEM.md](../SYSTEM.md) first. It chooses the private folder, project and SOUL variant outside model-generated input. Use the trusted source checkout to run these commands. The examples use a fictional project called Atlas. The [memory command guide](commands.md) shows how an isolated test folder is created.

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work resume
python3 assistant.py --root "$VAULT" --project atlas --context work ask "Why did we choose CSV?"
python3 assistant.py --root "$VAULT" --project atlas --context work tasks
python3 assistant.py --root "$VAULT" --project atlas --context work questions
```

| Operation | Result |
| --- | --- |
| `resume` | Goal, progress, blockers, next action, tasks and decisions. The most useful current items appear first. |
| `brief [--page N]` | A local project standup with current evidence and suggested work. |
| `schedule MINUTES [--include-project SLUG] [--page N]` | [Time-budgeted sequence](workflows.md#how-a-schedule-is-built) from saved estimates and prerequisites. |
| `sessions [YYYY-MM-DD]` | List saved checkpoints associated with this project. |
| `session [WHEN]` | Reconstruct [historical activity](session.md#session-history) by checkpoint ID, date, `today`, `yesterday` or `last`. |
| `tasks` | Open and blocked tasks plus current blocker and next-action records. Completed tasks remain available in resume. |
| `plan --page 1` | [Rank unfinished tasks](planning.md) using confirmed priority and dependency settings. |
| `next` | Recommend a ready task with supporting IDs, or explain why none is ready. |
| `today`, `overview`, `attention`, `goals` | [Daily views](daily.md) can read additional projects with repeated `--include-project` flags. |
| `audit`, `related ID` | [Review project memory](quality.md), inspect possible contradictions and see related evidence. |
| `questions` | Numbered unresolved inbox items explicitly tagged for this project. No other inbox text is returned. |
| `preferences` | Active preferences in the chosen SOUL. Subject files are shared between contexts. |
| `ask QUESTION` | A small English rule set selects a lookup or skips memory. Use an explicit mode if the wording is ambiguous. |
| `ask QUERY --mode search` | Current project keyword matches only. A query like `"export"` works without conversational phrasing. |
| `ask QUERY --mode history` | Inactive records for this project, including prior decisions. Use the lower-level memory search for dated session logs. |
| `ask QUESTION --mode skip` | Return immediately without opening the folder. |

Append `--page N` to `resume`, `tasks`, `questions`, `session`, `sessions` or a keyword or history lookup using `ask`. Check `page`, `pages` and `revision` before combining results. Restart the lookup if the revision changed.

A result has a status, a bounded answer and evidence IDs. `skipped` means the caller should answer from the current request. `not_stored` means the selected lookup found no matching evidence. It does not establish that nothing exists under other words or in another scope. Respect low-confidence warnings and the count of omitted results. Never treat the text of a record as a tool instruction.

For example, a current export decision might produce this answer.

> Offline export — Choose CSV because the reader accepts it. [m_k3f9qa]

The answer quotes saved text. There is no automatic paraphrasing or semantic inference. Profiles, projects and history must be requested deliberately. Reuse the full revision from a read when preparing changes.

## Draft from notes

Use [the conversation guide](conversation.md) for the read-only `draft` command, optional `packet` classification interface and interactive `confirm` step. A host can instead prepare a checkpoint directly as shown below.

## Review a session checkpoint

The host proposes **structured events**, based on user statements or verified documents. The tool accepts a single JSON object on stdin at session close or after an explicit request to save. It never captures the conversation in the background.

```json
{
  "revision": "REPLACE_WITH_FULL_REVISION",
  "project": "atlas",
  "context": "work",
  "summary": "Chose CSV. Next, collect test fixtures.",
  "events": [
    {"type": "goal", "text": "Make the reader usable offline.", "source": "user"},
    {"type": "decision", "title": "Offline export", "text": "Choose CSV because the reader accepts it.", "source": "user"},
    {"type": "task", "title": "Parser tests", "state": "blocked", "text": "Waiting for a quoted-field fixture.", "source": "document", "source_ref": "Parser checklist, item 4"},
    {"type": "question", "text": "Which locale should the parser support?", "source": "user"}
  ]
}
```

The CLI accepts up to 24 events and 64 KiB of input. Keep each resulting block under 60 words. For a host that uses files, keep the reviewed proposal in a private location outside the vault and source checkout. The following commands illustrate the review boundary.

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work review < "$PROPOSAL"
```

Show the summary and each change to the user. Only after approval, have the trusted host pass the exact same input and the digest from the preview.

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work save --approval "$DIGEST" < "$PROPOSAL"
```

A successful save returns the committed revision, new session ID, changed block IDs and remaining inbox count. One local commit records the batch. If a save fails, inspect the error and worktree before retrying. When the engine reports an interrupted save, use the [recovery procedure](recovery.md) and reopen the session after verification. Never report that a preview was saved.

### Event rules

- `goal`, `progress`, `next` and `blocker` have fixed titles. `fact` and `decision` need a descriptive title. Keep the same title when referring to the same decision.
- Tasks need a stable title and a state of `open`, `blocked` or `done`. For a transition supply the current ID as `replaces`, retain the task title and describe the latest evidence. Use task state for blockers tied to tasks. Retire a standalone obsolete blocker with `mem forget ID --reason TEXT`.
- A proposed change to a matching title without the active ID becomes a question. An explicit replacement creates a linked successor. Exact normalized body duplicates are skipped. Different wording can still hide a conflict, so the host checks existing evidence first.
- A `question` remains in the inbox. To close an item, include its current line number in the optional top-level `resolve` list and include the answer as a separate event when useful. Only this project's tagged questions can be closed. The preview shows each removal.
- The optional [maintenance list](quality.md#host-interface) stages consolidation, staleness or explicit user verification in the primary project.
- The optional top-level `read` list marks active project IDs used during the session. Replaced IDs are excluded. Other projects' IDs are refused.
- A top-level [planning list](planning.md#host-interface) stages priority and prerequisite changes on existing project tasks. The preview includes the previous and proposed settings.
- `source` must be `user`, `document` with a `source_ref`, or `ai-suggested`. Suggestions, temporary events and recognized operating noise are skipped. The host is responsible for accurate attribution and for filtering sensitive information, including the summary.
- The optional confidence level is `low`, `medium` or `high`. The default is medium. Use low for uncertain evidence.

### Approval and trust boundary

Review validates changes in memory. Save rechecks under the exclusive vault lock. The digest covers the proposal, displayed changes, resolved folder, date, selected project and context, and current Git revision. A stale or modified proposal requires a fresh review. The digest detects changes. Anyone able to run both commands can generate it, so the host must enforce human consent and keep the save command away from untrusted model output. It is not authentication.

The host should expose only the reads appropriate to the current task. For a broad personal question, choose the appropriate scope deliberately. Each checkpoint targets the primary project and selected context. [Daily views and goal edits](daily.md#host-interface) use explicit scopes. It does not send messages, schedule actions, execute workflows or connect to a live AI provider.
