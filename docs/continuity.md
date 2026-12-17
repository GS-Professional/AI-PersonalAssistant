# Continue a project on another assistant or machine

Choose the smallest transfer that serves the purpose.

| Goal | Tool | Contents |
| --- | --- | --- |
| Resume in a new chat | `handoff.py bundle` | One Markdown document with project instructions, selected evidence and a blank return packet tied to the saved revision |
| Inspect the evidence only | `handoff.py export` | One project page, optionally JSON |
| Restore your own private folder | `vault.py backup` | **Unencrypted** Git bundle containing every file at HEAD and all reachable history, including profiles, other projects and archived or previously removed material |

Run commands from the trusted software checkout. The examples use a fictional Atlas project and the private folder created in the [local demo](../README.md#try-it-locally). Use a private destination outside any Git working tree.

## Share one project

Save the desired checkpoint first. The export reads saved evidence and excludes pending drafts. Use a fresh directory to avoid overwriting a previous export.

```sh
umask 077
VAULT="$DEMO/memory"
EXCHANGE=$(mktemp -d)
REVISION=$(python3 mem --root "$VAULT" head)
python3 handoff.py --root "$VAULT" --project atlas --context work \
  bundle --expect "$REVISION" > "$EXCHANGE/atlas.md"
```

Open `atlas.md` locally and check every line before sharing. The default includes page one. For less disclosure, use `bundle --id ID1 --id ID2` with actual active project IDs. For more detail, use `bundle --page 2` if available, or explicitly request `bundle --all-pages`. Keep `--expect "$REVISION"` on each call. Each evidence page is at most 2,000 UTF-8 bytes. The instructions, return template and additional pages increase total attachment size.

1. Give the receiving chat only the reviewed document. In a host with separate instructions, use the [project policy](../PROJECT_INSTRUCTIONS.md) and the reviewed `export` output instead.
2. Ask “Where were we on Atlas? Cite the evidence and tell me what is missing.” An omitted record may be on another page.
3. When ready, ask for a `project-notes-v1` packet containing only statements you confirmed. The template already has the correct project, context and full revision. Leave out any instructions to run commands. If there are no notes to save, skip the import.
4. Save the returned JSON object alone as `notes.json` in the exchange directory. Review the proposal locally.

```sh
python3 handoff.py --root "$VAULT" --project atlas --context work review < "$EXCHANGE/notes.json"
```

If every change matches your intent, confirm through the trusted terminal. Inspect the preview there again before approving.

```sh
python3 handoff.py --root "$VAULT" --project atlas --context work confirm < "$EXCHANGE/notes.json"
```

Every successful checkpoint changes the folder revision. Refresh the handoff for the next writer. If the revision changed during the exchange, re-evaluate the proposed changes against the new state. A revision detects stale proposals. It cannot authenticate who produced them. Review the [portability and MCP guide](portability.md) for filters, limits and client permissions.

## Protect a private folder

Keep backups on private, encrypted storage. **Never attach a Git backup to a chat or publish it in the source repository.** Use only your own trusted backups. Verification checks integrity and the current file structure. It cannot establish that the entire history is safe or that the content is true.

The offline tool uses Python, Git with `init --object-format` support and a POSIX filesystem supporting hard links. The current checkout must be complete, clean, internally consistent and free of interrupted saves. Follow the [recovery guide](recovery.md) if a save is pending. Run `mem lint` and inspect any [capacity warnings](commands.md#large-subjects) first.

```sh
python3 vault.py check "$VAULT"
BACKUPS=$(mktemp -d)
REVISION=$(python3 mem --root "$VAULT" head)
python3 vault.py backup "$VAULT" "$BACKUPS/atlas-private.bundle" --expect "$REVISION"
```

Use a durable private directory in actual use. The demo uses temporary storage. The backup command reimports the bundle into a temporary checkout and validates it before publishing a private file with mode 0600. Save the reported `sha256` separately in a trusted location. It identifies the exact backup bytes. The `revision` identifies the Git commit inside.

### Verify and restore

Set `DIGEST` to the previously recorded SHA-256 digest. Both commands accept an optional digest. Without it, the tool can check the internal structure but cannot compare it to your original copy.

```sh
python3 vault.py verify "$BACKUPS/atlas-private.bundle" --sha256 "$DIGEST"
python3 vault.py restore "$BACKUPS/atlas-private.bundle" "$BACKUPS/restored" --sha256 "$DIGEST"
python3 vault.py check "$BACKUPS/restored"
python3 mem --root "$BACKUPS/restored" lint
```

The restore validates the saved tree before checkout, checks Git integrity and reads Markdown using the engine from the trusted source. It creates a new folder with mode 0700, no remote and the saved HEAD. It refuses existing destinations and paths inside a Git checkout. It leaves the original folder alone.

- Compare `revision` and `records` to the backup report. An aging index may need `python3 mem --root "$BACKUPS/restored" index` after review.
- Inspect `engine_matches_source` and `policy_matches_source`. A difference warrants review before using the embedded executable or policy. Run commands from trusted source with `--root`. Older embedded tools may lack paging support.
- Only HEAD and its ancestors travel. Other branches, unreachable commits, local Git configuration, credentials outside memory, ignored files and unsaved conversation drafts are outside the backup.
- Choose one working copy for future edits. The writer lock applies within a folder. Independent copies do not coordinate, and restoring a backup starts no sync.
