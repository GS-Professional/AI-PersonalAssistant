# Recover an interrupted save

A session can stop after updating a project file and before recording the inbox, session summary or Git commit. If the engine reports an interrupted save, keep the original folder intact. **Do not submit the notes again.** The pending save already contains the approved record IDs.

## Inspect before applying

Use the same trusted version of `mem` that began the save. Run the following from the software checkout with `VAULT` set to the original private folder.

```sh
python3 mem --root "$VAULT" recover
```

The preview takes a shared lock. Its JSON contains filenames, revisions and fingerprints. Keep it private because paths can identify people and projects.

| Field | What to check |
| --- | --- |
| `revision` | Current local Git revision |
| `files` | All files in this save, including ones already written |
| `pending` | Files still at their original contents or awaiting creation |
| `staged` | Approved versions already present in the Git index |
| `committed` | If true, Git already recorded this save. Applying only clears the pending marker. |
| `save` | Fingerprint of this particular save |
| `approval` | Fingerprint for applying this exact preview |

For example, an interrupted Atlas update might have already emptied `inbox.md` while `projects/atlas.md` still appears in `pending`. Recovery finishes the original update, including its session entry. An empty `pending` list alone does not show that the commit succeeded.

## Finish the save

Verify the affected files and original request. After approval, set `APPROVAL` to the full `approval` value from the preview. Use the same private checkout.

```sh
python3 mem --root "$VAULT" recover --apply "$APPROVAL"
python3 mem --root "$VAULT" lint
git -C "$VAULT" status --short
```

The apply command acquires the writer lock and repeats the checks. Only files still awaiting the approved content are replaced. Recovery returns the final revision. Expect a successful lint and a clean working tree. Start a fresh session and check `/changes` for project updates. Discard any earlier in-memory draft of the same work.

If recovery itself stops, preview again. An old approval stops working when the observed state changes. A completed save cannot be applied twice.

## When recovery stops

| Observation | What to do |
| --- | --- |
| No interrupted save, exit 1 | Inspect the last commit and working tree before retrying anything. A clean tree may mean the original save finished. |
| Another writer or Git operation in progress | Let the operation finish, then check the folder again. Investigate abandoned Git locks separately. |
| Unexpected changes, a different branch or an unrelated revision | Preserve the folder including `.git`. Inspect local changes and the earlier revision privately. The engine will not choose between competing edits. |
| Invalid journal or missing Git object | Preserve the evidence and use a trusted backup for comparison. A fresh clone alone cannot reconstruct uncommitted local data. |
| Lint reports a stale index after a date change | Check the saved records, then use `mem index` to regenerate the date-sensitive map and run `mem lint` again. |

Never delete the pending marker, force a reset or prune unreferenced Git objects to bypass a refusal. A fingerprint detects accidental changes and ties a retry to the preview. Anyone with direct access to the folder can modify its contents.

## Scope

Recovery covers the current engine's normal memory writes, including explicit capture, archival, consolidation, maintenance and assistant checkpoints. It does not cover folder initialization, direct text-editor changes, `mem git` for manual edits, unrelated Git operations or saves made with older executables. It requires the original working folder, its local Git objects and a filesystem where the Git directory and memory files support atomic rename across directories.

No background job runs. No data leaves the checkout. This mechanism handles interrupted processes. Separate backups are still necessary for storage failure or loss of the checkout.

[Engine commands](commands.md) · [Storage design](design.md) · [Interruption tests](../tests/test_recovery.py)
