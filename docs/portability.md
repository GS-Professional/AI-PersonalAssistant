# Carry a project between assistants

A handoff answers “Where were we?” from a specific saved revision. The private folder stays with its owner. Use the [project instructions](../PROJECT_INSTRUCTIONS.md) in a new conversation with one of these sources.

| Access available to the host | Read | Return |
| --- | --- | --- |
| File attachments | A reviewed Markdown snapshot | A JSON packet of proposed notes |
| Local MCP over standard input and output | Current project handoff, keyword search and plan | Optional packet generation |
| Trusted local session | `/handoff` or `/handoff FULL_REVISION` | Existing `/review` and `/save` flow |

Both portable paths leave final approval with the local user. There is no remote login, account connection, background sync or automatic upload. This is experimental. Only synthetic local checks have been run.

## Export just the saved project

These examples assume an existing disposable [Atlas project](session.md#try-a-fictional-handoff) and commands run from the source checkout. Keep exports and returned notes outside both repositories.

```sh
VAULT="$DEMO/memory"
umask 077
EXCHANGE=$(mktemp -d)
python3 handoff.py --root "$VAULT" --project atlas --context work export > "$EXCHANGE/atlas.md"
cat "$EXCHANGE/atlas.md"
```

Read the output privately before sharing it. In a file-only project, add the instructions and only the reviewed snapshot. Replace old copies when switching revisions. A snapshot can contain sensitive project details even after automatic screening. Removing a local snapshot cannot recall copies held elsewhere.

The snapshot shows the project, context, revision, task counts, unresolved question count and up to eight complete active records in a 2,000-byte Markdown budget. Goal, progress, blockers, suggested work and decisions receive priority. IDs, dates and warning labels stay attached. Missing records may have been omitted. The budget applies to the Markdown body. Use `export --json` for additional structured metadata.

- Staged notes, question text, profiles, personal goals, sessions, history, source references and other projects stay out of the snapshot. The selected context identifies the handoff. Project records are shared across contexts. Use distinct project names or separate folders for isolation.
- `export --since FULL_REVISION` compares the selected file with an ancestor. It reports counts of additions, edits, replacements and removals without exporting old text. A replacement chain still present in the subject counts once. If maintenance moved intermediate links to the archive, the endpoints may count as a removal and an addition.
- The revision belongs to the entire folder. Even an unrelated commit invalidates an old packet. Refresh, compare and recheck the notes. Never simply substitute a newer hash.

### Choose the scope

For a [single Markdown attachment](continuity.md#share-one-project), replace `export` with `bundle`. The template contains the actual scope, revision and an empty notes list. Both commands accept `--expect FULL_REVISION`, `--page N` and either `--since FULL_REVISION` or one to 24 distinct `--id ID` options. ID selection keeps input order and hides unselected records, project totals and suggested tasks. It includes warnings on selected evidence. Review the selected text for references to other material.

Use `export --json` to see `page`, `pages`, `omitted` and `revision`. Each request defaults to page one. An explicit `bundle --all-pages` combines the pages in one attachment. This may be large. The payload includes every selected record or, without IDs, the entire active project. Private [Git backups](continuity.md#protect-a-private-folder) serve a different purpose and must stay with the owner.

## Compare a saved revision

An export with `--since` labels changed records in the ordinary snapshot. To review only the changes, run the following locally with `REVISION` set to the full hash from the earlier handoff.

```sh
python3 handoff.py --root "$VAULT" --project atlas --context work changes --since "$REVISION" --json
```

Omit `--since` for the latest meaningful project update or add `--page 2` for more results. [Project changes](session.md#project-changes) explains the comparison boundary. This local view adds no MCP tools and does not create a return packet.

## Return notes for review

When the user asks to save, the assistant returns a `project-notes-v1` object as shown in the [instructions](../PROJECT_INSTRUCTIONS.md). Save just that object as `notes.json` in the private exchange directory. Avoid copying Markdown fences or an entire model response.

```sh
python3 handoff.py --root "$VAULT" --project atlas --context work review < "$EXCHANGE/notes.json"
python3 handoff.py --root "$VAULT" --project atlas --context work confirm < "$EXCHANGE/notes.json"
```

`review` generates a local preview. `confirm` independently rebuilds it, shows the original unverified notes, skipped lines and proposed changes, and requests `SAVE` through `/dev/tty`. Verify the speaker, each claim, and any replaced record. Approval treats accepted statements as user-confirmed. The revision identifies a saved state and cannot authenticate the sender. Any other answer cancels. A packet cannot choose an edit target or approve itself. Use the local session to resolve ambiguous replacements.

The private writer checks for a clean folder and the same revision under a lock. A successful save creates one local commit. Another agent needs a fresh handoff. The handoff tool never pushes commits. Dispose of exchange files according to your privacy requirements.

## Optional local MCP host

Run [mcp_server.py](../mcp_server.py) as a subprocess of a trusted client. This illustrative configuration uses placeholders for absolute paths. Client configuration formats vary.

```json
{
  "mcpServers": {
    "atlas": {
      "command": "python3",
      "args": [
        "/path/to/AI-PersonalAssistant/mcp_server.py",
        "--root", "/private/path/to/memory",
        "--project", "atlas", "--context", "work"
      ]
    }
  }
}
```

| Tool | Arguments | Result |
| --- | --- | --- |
| `memory_handoff` | Empty object to start. Pass the returned `revision` and positive `page` for later pages. | Current snapshot with full revision |
| `memory_search` | `revision`, `query` and optional positive `page` | Active project matches with IDs |
| `memory_plan` | `revision` and optional positive `page` | Ordered tasks and blockers |
| `memory_draft` | `revision` and `notes` | Unsaved packet and skipped count. Requires host flag `--allow-drafts` |

Only the host selects paths, project and context. The server exposes no approval, write, history, profile, provider or shell tool. A client with separate filesystem or shell privileges may have broader access. The subprocess makes no model calls. Its client can send tool results to a provider, so authorize the destination before connecting. The draft tool returns the proposed notes for local review, including any skipped by classification. It never returns a commit digest.

The adapter implements a small synchronous tools subset using newline-delimited JSON-RPC with a 64 KiB input limit per line. It accepts the 2025-06-18 and 2025-11-25 initialization flow and 2026-07-28 request metadata and discovery. It has no HTTP listener or remote authentication. [Transport](https://modelcontextprotocol.io/specification/2026-07-28/basic/transports/stdio), [versioning](https://modelcontextprotocol.io/specification/2026-07-28/basic/versioning) and [earlier lifecycle](https://modelcontextprotocol.io/specification/2025-11-25/basic/lifecycle) describe the protocol. [Local tests](../tests/test_portability.py) send messages over pipes and exercise stale reads, malformed frames, scope boundaries and terminal review. Compatibility with specific hosted products remains unverified.

## Optional assistant tools

Add `--assistant-tools` to the server arguments to expose extra project views. All require the full revision from `memory_handoff`. Only the host can enable these tools. The server still exposes no save or calendar export operation.

| Tool | Additional arguments | Result |
| --- | --- | --- |
| `memory_brief` | Optional `page` | Project standup, including blockers and suggested work |
| `memory_prepare` | Current task `id` and optional `page` | Task, direct prerequisites and possible keyword matches |
| `memory_record` | Current record `id` | Single active project record and warnings |
| `memory_trace` | Current task `id` | Saved prerequisites |
| `memory_impact` | Current task `id` | Downstream effects of a task |
| `memory_schedule` | `minutes` and optional `page` | Proposed sequence within a budget of 1 to 1,440 minutes |
| `memory_propose_plan` | `steps` and the additional host flag `--allow-drafts` | Unsaved [plan packet](workflows.md#return-a-proposed-plan) for independent local review |

With both opt-ins enabled, the client can draft notes or a plan. Task creation, changes to saved records and confirmation stay under separate local control. The new tools use the primary project alone. Cross-project scheduling is available through the trusted local assistant.
