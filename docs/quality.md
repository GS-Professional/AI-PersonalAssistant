# Review project memory

Two records can disagree even if their titles differ. Suppose one Atlas fact says “The reader waits 15 seconds.” and a second says “The reader waits 30 seconds.” A search for 30 may only match the second record. The assistant checks the active project before filtering the search results, so that answer still carries a possible conflict warning.

## Inspect the evidence

Use `/audit` or “Audit memory” for the current project. A typical result looks like this.

```text
Memory review · 1 finding. Check evidence before making changes.
Possible conflict · different numbers in matching statements
[m_ab12cd] Default timeout — The reader waits 15 seconds.
[m_ef34gh] Reader limit — The reader waits 30 seconds.
```

Use `/related m_ab12cd` to see other evidence linked to the selected record. These example IDs are fictional. Use the actual current IDs from your folder.

| Finding | Interpretation |
| --- | --- |
| Possible conflict | Similar wording with a changed number, negation or opposite term, or a different explicit choice for the same purpose. |
| Possible duplicate | Claim text matches after removing a matching label and normalizing case, whitespace and sentence endings. |
| Aging | An active non-task fact has gone over 180 days without an update or a recorded read. Check whether it still holds. |
| Stale | A prior review marked the record stale. It is excluded from normal recall. |
| Uncertain | The active record has low confidence. Look for stronger evidence. |
| Requires or required by | A stored prerequisite link between tasks, resolved to its current IDs. |
| Source | Both records have the same source reference. This does not establish independent corroboration. |
| Overlap | At least two terms match after common words are removed. The connection is a suggestion. |

The audit also reports the number of unresolved questions. Use `/questions` to see them. The last three relationship types appear in the related view. Both views stay local and use the primary project only. They leave read dates unchanged, even in sessions with extra projects and an enabled provider. They exclude archived content, proposals and other projects.

One page holds up to eight entries within a 2,000-byte answer budget. Use `/audit 2` or `/related ID 2` to continue.

## Act on an explicit decision

If the user confirms 15 seconds is correct, stage the surviving ID first.

```text
/keep m_ab12cd m_ef34gh
/notes
/review
```

Check both records in the preview. Only after approval, use `/save` and confirm at the terminal. The second record moves to the archive with its reason and the surviving ID. The first record retains its text and provenance. History remains available through `/history` and Git.

| Operation | Effect after review and approval |
| --- | --- |
| `/keep KEEP_ID ARCHIVE_ID` | Archive a member of a detected pair. Repeat with the same survivor for several matching records. Arbitrary pairs and task records are refused. |
| `/stale ID` | Mark an aging non-task project fact stale. |
| `/verify ID` | Restore a stale non-task fact after the user explicitly verifies it. Its current source becomes user and confidence becomes high. The prior attribution remains in Git. |
| `/undo-check` | Immediately remove the last staged maintenance action and invalidate the preview. |
| `/discard` | Immediately clear all staged changes, including ordinary notes. |

A stale record cannot be verified if a competing claim is detected in the proposed final state. Reloading clears maintenance targets. Any intervening commit invalidates a preview. These commands do not run global maintenance.

When the true value changed, use a [replacement](session.md#commands) with the original topic and kind. When uncertain, leave both records intact and ask for evidence. A repeated topic or a possible collision in newly submitted claims goes to the question inbox on an approved save. If two new claims conflict, both can wait there. Exact restatements may be skipped. The assistant never chooses a winner from dates alone.

## Search behavior and limits

Project search ranks the number of matched query terms before exact title and text matches. Simple English plural forms can match singular terms. Search and resume flag possible conflicts and aging facts. History is a separate lookup.

The checks are conservative English heuristics. They can miss paraphrases, different units, indirect contradictions and context changes. Similar text can describe different subjects. Compare the cited records before acting. The pair checks compare ordinary project facts with facts and decisions with decisions. The planner handles task states separately. No embeddings or external judge are involved.

## Host interface

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work audit
python3 assistant.py --root "$VAULT" --project atlas --context work related m_ab12cd --page 1
```

A trusted host can include this optional fragment in a [structured checkpoint](assistant.md#review-a-session-checkpoint). In the JSON form, `id` is the record to archive and `keep` is the survivor.

```json
{
  "maintenance": [
    {"op": "keep", "keep": "m_ab12cd", "id": "m_ef34gh"},
    {"op": "stale", "id": "m_ij56kl"},
    {"op": "verify", "id": "m_mn78op"}
  ]
}
```

Up to 24 actions can share a checkpoint. The host must present the full preview. A model cannot invoke these operations through a planner action or classification label.

## Synthetic evaluation

[Review tests](../tests/test_quality.py) exercise collisions, approval, stale records, related evidence and scope. The [cold recall test](../tests/test_recall.py) creates fictional memory, clones it locally and starts fresh processes for 20 cases. Seventeen use the assistant and three check low-level identity, people and workflow retrieval. The checks require expected record IDs for positives and empty evidence for negatives. They also verify that the clone remains clean at its original revision.

These cases check deterministic behavior on a fixed fixture. They do not measure accuracy on real conversations or live models.
