# Personal memory and connections

A project decision can have a useful connection to a person or procedure. The assistant keeps each claim in its own subject file. An approved connection stores the two record IDs separately. A local lookup can follow that connection without copying personal information into the project.

## Try a fictional example

Start a [disposable session](session.md#try-a-fictional-handoff) with Atlas as the primary project and work as the context. Stage these lines.

```text
Remember that I prefer short examples for explanations.
Remember that Maya prefers morning meetings.
/learn delimiters Format | Commas separate fields.
/workflow review Checklist | Check the export with a small fixture.
/note We chose CSV for exports because the reader supports it.
/review
```

Read the preview. Verify the text and the proposed file for each personal claim. Use `/save` and the separate terminal approval only if the changes are correct. Now ask **When does Maya prefer meetings?** and **What do you remember about exports?** Each answer includes the matching record ID.

If you know the meeting preference is relevant to the export decision, connect the two records with `/link PERSON_ID DECISION_ID`, using their actual IDs. Inspect `/review` again and approve the link. Then try the following.

| Request | What to expect |
| --- | --- |
| `/recall maya` | Maya's matching claim followed by the linked export decision, with citations. |
| `/connections DECISION_ID` | The decision, approved connections and separately labeled suggestions. |
| `/links` | Connections for this project and context, each with its own ID. |
| `/handoff` | Project evidence only. No traversal into people, profiles or workflows. |

A connection records relevance. It cannot establish that Maya made the decision or caused the choice of CSV. The decision's own record supplies the reason.

## Where claims live

| Staged input | Destination | Visible through local personal recall |
| --- | --- | --- |
| `/identity Role \| I study design.` | Selected `SOUL.md` | Selected context |
| `/prefer Examples \| Start with a short example.` | Selected `SOUL.md` | Selected context |
| `/person maya Schedule \| Maya prefers morning meetings.` | `people/maya.md` | Shared across projects and contexts |
| `/learn csv Quoting \| Double internal quotes.` | `knowledge/csv.md` | Shared across projects and contexts |
| `/workflow releases Checklist \| Check offline import.` | `workflows/releases.md` | Shared across projects and contexts |
| `/link ID ID` | `contexts/work/links/atlas.md` in this example | One project and context |

Use a vertical bar (`|`) between the title and text in the five claim commands. Subject slugs use lowercase letters, numbers and internal hyphens. The default context uses `SOUL.md` and `links/<project>.md` at the root. Work and personal profiles remain independent. Shared files are local to the folder. Context selection controls retrieval. Anyone who can read the entire folder can inspect all contexts and Git history.

The session recognizes a limited set of explicit English statements beginning with “Remember that” or “Please remember that”. Examples include “I prefer…”, “I study…”, “I work as…” and a single name followed by “prefers…”. A preference expressed as “I prefer X for Y” uses Y in its heading to flag later changes. For ambiguous names, other languages or precise headings, use the commands. Other remember requests can be treated as project notes. Check `/notes` and the review before saving.

## Find evidence

- **What do you remember about me?** and **Who am I?** read only the selected profile. This lookup never expands connections into projects or shared subjects.
- `/recall TERMS` matches all significant words across the subject slug, heading and claim. It supports simple plural matching and exact current IDs. To narrow the subject, use `/recall people/maya`, `/recall knowledge/csv quoting` or `/recall workflows/releases`. Direct matches come first. Confirmed links add at most one step and each record appears once.
- Exact IDs, subject names and headings rank first. For equally strong word matches, recall favors records without conflict or aging flags, then higher confidence and more recent updates or recorded reads. Uncertainty labels stay visible regardless of rank.
- [Memory health](consolidation.md#check-memory-health) summarizes this scope without returning individual claims.
- `/connections ID` starts from a current claim. Possible links come from a shared source reference or at least two shared terms. They stay suggestions until explicitly linked. `/related ID` remains the project-only inspection tool.
- `/timeline ID` starts at the current version and follows verified predecessor links within the same file. Earlier claims are labeled superseded. The view stops at a removed or archived predecessor. Use the trusted local history tools for a deeper investigation.
- Append `--page 2` to any of these commands or `/links` to see another page. The visible answer fits eight entries and 2,000 UTF-8 bytes per page, or 1,000 bytes for a timeline. A “not stored” result applies only to the selected scope.

These requests scan the selected profile, primary project and shared subject files locally. The assistant never scans other projects for these results, even with `--include-project`. Session logs, inbox text, personal goals, archive files and unaccepted proposals stay out. Use `/goals` for goals. Low confidence, age and possible conflicts are review signals.

## Correct, consolidate or archive

| Command | Effect after approval |
| --- | --- |
| `/correct ID NEW CLAIM` | Supersede a personal claim in its original subject and keep its history. |
| `/forget ID REASON` | Move a personal claim to the archive with a reason. Earlier commits remain intact. |
| `/unlink LINK_ID` | Archive the connection while retaining both endpoint records. |
| `/undo-memory` | Remove the last staged personal action immediately, without writing. |

Use `/replace` for project corrections and the [project review commands](quality.md) for competing project claims. A repeated personal statement is skipped. A changed statement with the same heading or a detected conflict requires review of the existing claim. The comparison rules cannot detect every contradiction.

Links refer to exact versions. Replacing or archiving one endpoint makes the old link inactive. `/links` shows its ID without revealing the retired text. Unlink it and approve a new pair if the new claim is still relevant. This also applies when a project decision changes. No relationship transfers automatically.

## Integration and privacy

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work recall "maya"
python3 assistant.py --root "$VAULT" --project atlas --context work connections "$RECORD_ID"
python3 assistant.py --root "$VAULT" --project atlas --context work timeline "$RECORD_ID"
python3 assistant.py --root "$VAULT" --project atlas --context work links --page 1
```

The trusted host can provide up to 24 actions in the optional `personal` list of a [reviewed checkpoint](assistant.md#review-a-session-checkpoint). Save new claims before linking them. The following example uses fictional IDs for two previously saved records.

```json
{
  "personal": [
    {"op": "person", "about": "maya", "title": "Schedule", "text": "Maya prefers mornings."},
    {"op": "link", "id": "m_ab12cd", "other": "m_ef34gh"}
  ]
}
```

The host rechecks IDs, project, context and Git revision before saving. `/reload` clears staged personal actions. Each accepted checkpoint is one local commit. Keep the session summary neutral because summaries are shared. Use the current engine for all writers before introducing link files. Older copies can reject the format.

These local actions bypass provider callbacks. Recognized personal statements are excluded from project classification and rejected in portable project note packets. This is a narrow language filter. Never put sensitive information in a provider-enabled question, a project claim, a shared summary or a snapshot. No automatic redaction can detect every disclosure. [Synthetic tests](../tests/test_personal.py) cover local isolation, approval, retrieval and archival.
