# Review captured notes

The assistant supports two starting points for an update. Use `/note` during a [session](session.md) to hold a draft in process memory. Use `mem capture` to save a short note to the shared inbox immediately and decide where it belongs later. Each capture already has a local Git commit.

**The inbox is shared across projects and profiles.** Open it only in a trusted local session. Select lines you can confirm are user statements. Check the project and context before filing. A line number refers to one folder revision.

## Try a batch

From the source checkout, start with an empty disposable folder.

```sh
DEMO=$(mktemp -d)
python3 mem init "$DEMO/memory"
python3 mem --root "$DEMO/memory" capture "We chose CSV for exports."
python3 mem --root "$DEMO/memory" capture "I prefer examples before formulas."
python3 mem --root "$DEMO/memory" capture "Maybe we should switch formats."
python3 mem --root "$DEMO/memory" capture "We chose CSV for exports."
python3 agent.py --root "$DEMO/memory" --project atlas --context work
```

At the session prompt, inspect the queue and select four captures.

```text
/inbox
/consolidate 1 2 3 4
```

| Line | Proposed action | Result after approval |
| --- | --- | --- |
| 1 | `add` | A decision in `projects/atlas.md` |
| 2 | `add` | A preference in `contexts/work/SOUL.md` |
| 3 | `skip` | The tentative statement stays in the inbox |
| 4 | `consume_duplicate` | The preview cites line 1 and a single decision is saved |

`/consolidate` produces a local preview immediately. Inspect the files, claims and proposed removals. `/save` shows the preview again and requests `SAVE` on the terminal. Approval produces one local checkpoint for the whole batch, including an updated index and a short session entry. Run `/inbox` again for new line numbers. The example leaves one capture.

## Selection and review rules

- `/inbox 2` opens the next page of four entries. Question bodies, likely sensitive text and long notes are hidden here. Filters are imperfect. Inspect the private folder directly if needed.
- Select 1–24 distinct line numbers. `/consolidate 2 4` replaces the previous selection. `/consolidate none` clears it. `/discard` also discards other drafts. Neither removes captured notes from disk.
- File inbox notes separately from session drafts. `/notes` shows the selection. `/review` repeats the preview. After a cancelled save, review again before retrying.
- Only explicit local rules classify selected lines. Recognized identity and preference statements go to the selected profile. A named person's preference goes to a shared person file. Clear project statements go to the primary project. Review the destination carefully. A matching phrase cannot establish who wrote a note or which project it belongs to.
- The preview compares each candidate with the whole selection and existing records. A competing decision or possible contradiction stays pending. Use `/replace ID NOTE` or `/correct ID TEXT` for a reviewed correction. Check remaining captures again afterwards.
- `?` questions, uncertain or unclassified text, and filtered notes stay in place. Handle project questions with `/questions` and `/resolve LINE`. For custom filing or deliberate removal of a resolved capture, use the [engine review workflow](commands.md#write-and-review).
- If every line is held, there is no checkpoint. A stale revision, invalid record or size limit prevents saving the batch. Use `/reload` after a revision change, inspect the queue and select again.

## Check memory health

`/health` reports counts for the primary project, selected profile and shared people, knowledge and workflow records. It excludes other projects, other profiles, goals, sessions and archives. It also counts inactive connections for this project and profile, unresolved project questions and non-question captures across the shared inbox. The report contains no claim text.

Use `/audit` for [project findings](quality.md), `/links` for connections and `/recall` for specific subjects. An aging fact has gone more than 180 days since its last recorded read or update. Unpaged files at or above 80% of their visible byte limit count toward the capacity warning. Counts can overlap. The report changes no records and sends no data to a provider.

[Implementation](../consolidation.py) · [Regression tests](../tests/test_consolidation.py)
