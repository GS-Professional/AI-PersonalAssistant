# Portable memory design

## Resolved choices

| Question | v1 decision |
| --- | --- |
| Multiple agents | One writer at a time in a shared working tree. Other writers wait for the lock. The host hands off the latest revision between agents. |
| Forgetting | Archive with a reason. Preserve working-tree history and Git history. No purge command. |
| Consolidation input | For manual review, inspect the inbox and relevant daily session log. The [session preview](consolidation.md) classifies only selected captures against stored records. Avoid full transcripts. Track missed facts during later evaluation. |
| Context | Select the default, work or personal SOUL with `--context`. Subject files and the session index are shared. Each context selects preferences, personal goals and project connections. Filesystem access spans all contexts. |
| Retrieval gate | The host follows the instruction in SYSTEM.md. If unsure, make a small targeted lookup. No additional model call. |
| Vectors | Review keyword retrieval after two verified misses for a known block or more than 500 blocks. Inspect the failed cases before adding an index. No automatic switch. |

## Storage contract

The [work plan](workflows.md#return-a-proposed-plan) format is a proposal exchanged between assistants. Its temporary labels are resolved in memory before a commit. The writer stores each confirmed task as a normal project record with stable prerequisite references. The optional `minutes` metadata field holds a positive decimal integer from 1 through 1,440. Older embedded engines may reject this field. Use the current trusted checkout for every writer before introducing estimates.

The public source repository contains no runtime memory. The tool creates these files in a **separate** folder only when explicitly initialized.

| Path within the private folder | Meaning |
| --- | --- |
| `mem`, `SYSTEM.md`, `.mem-v1` | Executable, policy and format marker |
| `SOUL.md`, `contexts/work/SOUL.md`, `contexts/personal/SOUL.md` | Independent, initially empty profiles |
| `INDEX.md` | Generated startup map with latest session, outstanding notes and maintenance counts |
| `GOALS.md`, `contexts/<context>/GOALS.md` | Optional context-specific personal goals, excluded from the compact index |
| `links/<project>.md`, `contexts/<context>/links/<project>.md` | Optional local connections between current record IDs, separated by context and project |
| `people/<slug>.md` | Named people, including situational preferences |
| `projects/<slug>.md` | Goals, current progress, blockers, next actions and decisions |
| `knowledge/<slug>.md` | Reusable facts |
| `workflows/<slug>.md` | Procedures |
| `inbox.md` | Timestamped unclassified notes |
| `sessions/YYYY-MM-DD.md` | Session summaries appended during consolidation |
| `archive/<original-path>` | Retired blocks kept under their original subject |

A file starts with one level-one title. Each claim has a level-two heading, a short body, and one metadata comment. A human can edit Markdown while the CLI is idle. Agents must use the CLI. Unknown fields and unparsed text fail validation to prevent silent loss during a rewrite.

```markdown
# atlas

## Offline export

Use CSV because the offline reader imports it.

<!-- id: m_k3f9qa
kind: decision
about: atlas
source: user
confidence: high
created: 2026-01-15
updated: 2026-01-15
last_read: 2026-01-15
status: active
-->
```

IDs are generated from six lowercase letters or digits after `m_` and checked across the folder. Identity and standing preference blocks use `about: self`. The other kinds are fact, decision, procedure, goal, episode and link. Personal goals use `about: self`. See [daily planning](daily.md) for optional project links and task due dates. Use `--group projects` to place a fact in a project. A document requires a source reference. Unconfirmed AI suggestions stay out of normal results. Low-confidence records carry an uncertainty warning.

A supersession creates a new ID with `supersedes` and marks the old block `superseded` with `superseded_by`. Both directions are checked. Forgetting archives a block and records its reason. Neither operation edits past commits, other mentions or external copies.

A [connection](personal.md) is a user-approved block of kind `link`. The subject is the project slug. Its text holds two distinct IDs in lexical order separated by ` ↔ `. Lint verifies both endpoints exist in the permitted scope, including historical versions. Only two active endpoints allow traversal. A retired connection stays in the archive. Neither endpoint file needs to store the link.

## Retrieval and maintenance

The engine uses **UTF-8 byte limits** as conservative bounds for byte-based tokenizers. They can be much stricter than a provider's token count, especially for non-ASCII text. The visible profile and compact index each get 400 bytes. The optional subject gets 2,000 bytes per page. Search returns up to 1,000 bytes per page of headings and evidence labels. Show returns one block within 1,000 bytes. The policy, command diagnostics and a manually requested full map are separate. Pages preserve complete records in display order. Request additional pages only as needed.

Each subject still has a single Markdown file. The writer groups active records into 2,000-byte sections and inserts `<!-- page -->` between sections on reviewed saves that cross the limit. It reflows paged subjects as they change. Metadata and inactive claims do not count toward the visible page size. Lookup pages can differ from file sections because search and recency change the order. The [pagination command](commands.md#large-subjects) handles oversized files created by older or low-level writers.

[Session recall](session.md#session-history) uses the exact project reference and the first-parent history of each checkpoint on demand. The [offline backup tool](continuity.md#protect-a-private-folder) preserves the Git history needed to reconstruct those earlier versions. Project handoffs intentionally carry only selected current evidence.

Load reads the selected profile, index and optional subject. Search and ID lookup scan files locally as needed. Validation and writes scan the collection for global invariants. These disk scans do not feed the entire collection into the assistant. Subject ranking uses recent update dates. Keyword search gives more weight to heading and subject hits than body hits.

Maintenance is a review operation. It proposes marking facts and episodes stale after 180 days without use or updates. It proposes archiving active blocks of a project after 90 days without updates or a linked session. An unfinished task with a deadline or follow-up is exempt from age-based staleness and keeps its project out of the inactive-project list. Chains longer than four generations retain the newest two in the subject and move older superseded blocks to the archive. Preferences and identity have no age-based expiry. Reads never touch files. Accepted consolidation plans can advance last-read dates.

## Interrupted saves

After validation, the engine stores the exact proposed contents as local Git objects. Before replacing any memory file it writes a private journal at `.git/mem-pending.json` with the starting branch and revision, a unique save identifier, the operation, destination paths, object IDs and before and after hashes. The journal stays out of tracked files. While it exists, the engine blocks normal reads and writes so another session cannot consume a partial update.

The engine replaces files by atomic rename, checks the staged objects and records the batch in one commit with a `Memory-Save` fingerprint. The journal is removed after the commit is verified. [Recovery](recovery.md) compares the journal with the current files, staging area, branch and revision. A matching commit with the original parent permits cleanup without another commit. A competing edit or missing object stops recovery. The fingerprint detects accidental corruption and binds the preview to its observed state. It provides no authentication.

## Operational limits

- A POSIX advisory lock covers cooperating clients in **one checkout**. It does not coordinate disconnected clones. Use one host checkout or hand off the latest private revision before another agent starts. No background sync, push, pull or remote creation is implemented.
- The host chooses the context and controls approval. Explicit writes assume a trusted caller. A shell-capable agent with unrestricted filesystem access can bypass the CLI. Inspect copies of the executable and policy before using them.
- Normal writes refuse a dirty working tree. The pending journal and Git objects belong to one working folder. Keep its Git directory and memory files on the same filesystem. Process recovery cannot guarantee durability across media failure, a power cut or manual removal of pending objects. Initialization and manual edits have separate lifecycles. Reverting a completed commit remains a deliberate Git operation.
- Memory is plaintext. Restrict access to the entire directory, including Git history. Simple pattern checks cannot recognize every secret. Never provide sensitive values through arguments, plans or logs. An archive is recoverable and cannot satisfy a request for irreversible erasure.
- A deployment with separate hosts would need a trusted writer service or coordinated handoff, authentication, consent and a recovery procedure. Those are later decisions.

## Multi-turn execution

The [session runtime](session.md) pins a revision, reads the selected SOUL and projects only the selected subject's row from the index into the opening response. A planner can request current project evidence or choose records for an answer. It cannot submit edits. The session separates note classification, review and the trusted approval callback. The memory engine retains responsibility for the final revision check and commit.

## Memory quality

The [primary-project review](quality.md) groups similar statements before comparing their values. New claims that may conflict are held for review. Existing records stay intact until the user explicitly chooses a resolution. Relationship suggestions are computed on demand. The [cold recall checks](../tests/test_recall.py) exercise retrieval on a clean local clone.

## Portable sessions

The [handoff adapter](portability.md) exposes a bounded view of the primary project. The host binds the project and context. The local MCP process has read tools and an optional note packaging tool. A separate trusted process interprets a returned packet against the same revision and asks for approval. The revision prevents accidental stale writes. It supplies no proof of authorship.

## What comes next

1. Evaluate the [conversation adapter](conversation.md) with an authorized model host. Compare the same selected notes against local rules and measure missed claims, false memories and incorrect replacements. Keep side effects behind explicit permissions.
2. Evaluate end-to-end answers and handoffs using opt-in workloads after the assistant exists. Measure unsupported claims, forgotten decisions, false retrieval, stale recall, wrong-context preferences and retrieval cost.
3. Decide where the private folder lives and which adapters are useful. Revisit semantic indexing only if the evidence justifies it.

The test suite exercises a fresh CLI process per request and includes 20 synthetic retrieval questions. These check returned IDs and missing results. Live language-model behavior, hosted project integrations and real user data are outside these checks.
