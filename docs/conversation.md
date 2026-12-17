# From session notes to a reviewed checkpoint

A host can now bring selected notes to the assistant at “save memory” time. The assistant proposes changes and shows the source of each one. A separate confirmation step writes the approved batch. No background listener, model account or transcript store is involved.

## Local example

Use a private test folder outside the source checkout, as in the [memory walkthrough](commands.md). A trusted host selects the project, SOUL context and original speaker roles. Supply short excerpts relevant to this one project, one claim per line. The following example uses fictional notes.

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work draft <<'JSON'
{
  "project": "atlas",
  "context": "work",
  "turns": [
    {"role": "user", "text": "Our goal is offline support."},
    {"role": "assistant", "text": "Maybe support XML too."},
    {"role": "user", "text": "We chose CSV for exports because the reader accepts it."},
    {"role": "user", "text": "Parser tests are blocked on a missing fixture."},
    {"role": "user", "text": "Next, collect the fixture."}
  ]
}
JSON
```

The expected preview contains one goal, one decision, one blocked task and one next action. The XML suggestion is excluded. A claim keeps the user's original line, with surrounding whitespace trimmed. Task records add a status prefix. A reference such as `t3.l1.<hash>` identifies the turn, line and a short hash of the selected project, context and text. It helps match evidence to the supplied notes. It does not authenticate the speaker or link to a provider's chat history.

| Result | Meaning |
| --- | --- |
| `draft` | Inspect the proposal, review and skipped items. No files have changed. |
| `no_changes` | No eligible new information was identified. Skip saving. |
| Exit code 2 | The input or worktree failed validation. Check the reason and reload if needed. |

To try the terminal path, send the same input to `draft` and pipe its output to `confirm`. Keep private notes outside the code checkout. A host can use stdin directly to avoid a temporary file.

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work draft < "$SELECTED_NOTES" |
  python3 assistant.py --root "$VAULT" --project atlas --context work confirm
```

Confirmation regenerates the preview from the proposal, ignoring any supplied digest or rendered review. Read the complete terminal preview. Only typing `SAVE` at the controlling terminal approves it. Other responses cancel. A changed revision invalidates the proposal. A terminal-less host must use its own trusted approval process with the [review and save API](assistant.md#review-a-session-checkpoint), passing the inner proposal only. Never pass model output directly to the save command.

## How the local rules decide

- Recognize explicit English statements about goals, progress, blockers, next actions, decisions, named tasks and requests to remember a fact. For example, “We chose CSV for exports” gives the decision the title “exports”. “We switched to TSV for exports” can propose replacing that same decision.
- For precise titles, use short forms like `Decision: Storage — Use SQLite.` or `Task: Parser tests — Collect fixtures.` Follow-up lines like “Parser tests are done” propose linked task transitions.
- When the same topic has different values in one batch, route both to the inbox for clarification. An explicit switch, task transition, progress update or next action can propose replacing a unique current entry. The review shows the earlier record. A classifier label alone cannot replace progress or the next action.
- Ignore repeated text, routine questions, recognized temporary statements, bare acknowledgments and assistant, tool or system turns. Use `Open question: Which locale?` to preserve an unresolved issue. Check the skipped list for unrecognized wording or lines that need splitting.
- Refuse the batch if a recognized user instruction withdraws permission to remember something. Remove the private material before retrying. This guard does not delete existing records. For an archival request, use the dedicated forget command.
- Exclude turns containing recognized credentials, quoted passages or sensitive patterns. These filters are incomplete. The trusted host must omit secrets, personal details without consent, unrelated projects and third-party material before calling the tool.

Only selected user lines are candidates. The original turn list is never committed. Accepted excerpts become plaintext in memory and Git history. An unresolved question retains its text in the inbox, with the reference available in the preview. The generated session summary lists the project and event categories. A host can edit the inner proposal for a more useful summary and run review again.

## Optional model classification

A host that already has a model can supply semantic labels. The standalone draft command makes no provider request. An [opt-in session classifier](providers.md) receives eligible excerpts and instructions, without the vault, existing project records, full transcript or access to the approval step.

### Python adapter

```python
from assistant import draft

def prepare_session(root, selected_notes, classify_with_host):
    # The host supplies a function that returns a list of labels.
    return draft(root, "atlas", "work", selected_notes, classify=classify_with_host)
```

The callable receives a dictionary with `instructions` and `excerpts`. The latter maps evidence references to user lines. The callback runs outside the vault lock. Failures must stop the review. A new memory commit during classification invalidates the pending preview.

### CLI adapter

1. Run `packet` with the same options and input as `draft`. Inspect the filtered excerpts. Send only the `request` object to an authorized classifier.
2. Ask for a JSON array of labels. A label requires `ref` and `type`. Use only references from the current packet. A fact, decision or task needs a title copied from the same excerpt. Only a task may include a state. Example output for a line mentioning the reader appears below.
3. Add the returned array as `labels` and the original packet's Git revision as `revision` to the original input. Submit that object to `draft` in the same scope. The engine reconstructs claims from the selected lines. The label list replaces local classification for this call.
4. Review and confirm separately. Reject any proposal whose meaning or scope is wrong.

```json
[{"ref":"REPLACE_WITH_PACKET_REFERENCE","type":"fact","title":"reader"}]
```

The label validator rejects unknown or repeated references, invented titles, extra fields, unsupported task states, proposed source text, memory IDs and approval instructions. A model can still misclassify a genuine statement. The local rules can miss paraphrases, sarcasm, negation or changes of topic. This is why all proposed writes remain reviewable.

## Limits

Use up to 64 selected turns, 64 eligible lines and 24 candidates per checkpoint. Each input is limited to 64 KiB. The local filter asks for shorter lines beyond 54 words or 360 UTF-8 bytes. One batch targets a single project. Standing personal preferences still use the dedicated SOUL commands. No provider was connected for the synthetic tests.
