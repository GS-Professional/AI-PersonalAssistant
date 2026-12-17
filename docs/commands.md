# Command reference

The project root contains the program. A memory folder is a separate, private Git working tree. The examples below use a disposable local directory and fictional subjects. No remote is created. An existing vault should only be opened with reviewed code and policy.

## A fictional session

From the source checkout on Linux or macOS with Python 3.10+ and Git, the following commands create an empty temporary vault. Initialization refuses an existing target and a location inside a Git checkout.

```sh
DEMO=$(mktemp -d)
python3 mem init "$DEMO/memory"
cd "$DEMO/memory"
./mem --context work load
./mem capture 'Atlas needs CSV because the offline reader imports it.'
./mem capture '? Confirm the delivery date.'
./mem consolidate
```

The interactive review accepts one JSON change per inbox line, or `skip`, `ask` and `drop`. For the first line enter the following proposed change.

```json
{"op":"add","kind":"decision","about":"atlas","title":"Offline export format","text":"Use CSV because the offline reader imports it.","source":"user","confidence":"high"}
```

Enter `ask` for the second line. Provide a short session summary, inspect the proposed changes, and accept only when they are correct. The question remains in the inbox. A preview changes no files. A successful save commits the change, session, inbox and regenerated index together.

```sh
./mem lint
./mem --context work load --subject projects/atlas
./mem search CSV --subject projects/atlas
./mem head
```

Use the real returned ID and full revision in subsequent commands. The IDs below illustrate the syntax.

```sh
./mem show m_k3f9qa
./mem --expect "$REVISION" supersede m_k3f9qa --source user --text 'Use TSV for the new reader.'
./mem search CSV --history
./mem changes "$REVISION"
```

## Host options

Place options before the command. `--root PATH` defaults to the directory containing the executable. `--context default|work|personal` selects exactly one SOUL variant. `--wait SECONDS` controls the lock timeout, default 10 seconds and maximum 120. `--expect SHA` rejects a change based on an older revision. Use the same context and checkout across a session. Pass arguments directly from a trusted host. Never interpolate model output into a shell command.

## Read and inspect

| Command | Purpose |
| --- | --- |
| `load [--subject projects/atlas]` | Return the selected profile, compact index and optionally one active subject. |
| `search QUERY [--subject GROUP/SLUG]` | Rank keyword matches. Return IDs, files, labels, dates and headings. |
| `search QUERY --history` | Include superseded, stale, archived and session records. |
| `search QUERY --proposals` | Also include unconfirmed suggestions. |
| `show ID` | Inspect an exact block, its file and neighbouring IDs. Check source and status. |
| `head` and `changes SHA` | Get a checkpoint and list subsequent commit summaries, newest first. |
| `index --full` | Print the full active subject map without rewriting the bounded startup index. |
| `lint` | Check structure, IDs, duplicate titles and text, links, dates, credentials, budgets and index freshness. |

## Large subjects

Append `--page N` to a subject load, search or changes command. The first page is 1. Read the page count on stderr, keep the original query and pin the revision on later reads. These examples assume that page two exists.

```sh
REVISION=$(./mem head)
./mem --expect "$REVISION" load --subject projects/atlas --page 2
./mem --expect "$REVISION" search reader --subject projects/atlas --page 2
```

Reviewed assistant checkpoints organize changed subjects automatically. A legacy file or direct `add` can leave a subject above the page budget. In a clean working folder, preview the affected names and sizes with `./mem paginate`. Review them, then run `./mem --expect "$REVISION" paginate --apply` using the revision from before the preview. This saves Markdown page breaks and rebuilds the index in one commit. Run `./mem lint` afterwards. Profiles keep their separate 400-byte limit. Move secondary preferences into a suitable subject when needed.

Use the current trusted executable for every writer. For a folder created by an older version, run `python3 mem --root "$VAULT"` from the software checkout in place of `./mem`. The embedded script does not update automatically. See [offline transfers](continuity.md) for compatibility checks.

## Write and review

| Command | Purpose |
| --- | --- |
| `capture TEXT` | Append one note to the inbox. Use a leading question mark for a conflict. |
| `add --kind KIND --about SLUG --text TEXT --source SOURCE` | Make an explicit, classified change. Optional flags include `--group`, `--confidence`, `--title` and `--source-ref`. |
| `update ID --text TEXT` | Edit a detail in an active block. Also accepts title, confidence or source reference. Changed decision text requires supersession. |
| `supersede ID --text TEXT --source SOURCE` | Replace an accepted claim with a linked successor. Keep both IDs. |
| `confirm ID` | Promote an AI suggestion only after the user accepts it. |
| `forget ID --reason TEXT` | Move an active subject block into the archive with a reason. No erasure. |
| `verify ID --source user` | Return a reviewed stale fact to active use. A document needs `--source-ref`. |
| `consolidate` | Review the inbox interactively. With noninteractive stdin, list numbered notes and the current revision. |
| `maintain` | Preview decay, inactive projects and older generations. Only `--apply` changes records. |
| `index` | Rebuild the compact map. Already up-to-date returns exit code 1. |
| `recover` | [Preview an interrupted engine save](recovery.md). Supply `recover --apply APPROVAL` with the reviewed fingerprint to finish it. |
| `git MESSAGE` | Commit reviewed, validated manual edits to known memory files. It refuses staged changes or missing IDs. |

Exit codes are 0 for success, 1 for no result or no changes, 2 for a refused command and 3 for a failed lint check. Inspect stderr. If a batch failed, check the working tree before retrying.

## Noninteractive review

Request the inbox and latest session information with `consolidate` using closed stdin. The host reviews the relevant log and supplies a JSON plan via `consolidate --plan -`. The plan must name the current full revision. For nondefault profiles include the matching context. Input may also be a private file **outside the vault**. Keep the exact same plan for the approved `consolidate --plan - --apply` call.

```json
{
  "revision": "REPLACE_WITH_FULL_HEAD",
  "context": "work",
  "project": "atlas",
  "summary": "Chose CSV. Next, confirm the delivery date.",
  "read": [],
  "actions": [
    {
      "line": 1, "op": "add", "kind": "decision", "about": "atlas",
      "source": "user", "confidence": "high", "title": "Offline export",
      "text": "Use CSV because the offline reader imports it."
    },
    {"line": 2, "op": "ask"}
  ]
}
```

Each line number is one-based and can occur once. Omit a line to keep it unchanged. Use `ask` for an unresolved question and `drop` only for confirmed noise or duplicates. Other actions are `add`, `update` and `supersede`. Use `id` for existing blocks. The optional `read` list records active IDs used this session. The optional `project` associates the episode with a known project for inactivity review. Session files use the host's local date.

Plans are data provided by the host. The CLI does not infer claims from prose, prove that a source is authentic, or decide if two paraphrases contradict each other. A human or future assistant must check those judgments. Preview IDs for new blocks are temporary. Use the IDs read after saving.
