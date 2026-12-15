# Design and implementation plan

## Product goal

A new assistant working in a familiar project should be able to say what was decided, what changed, which evidence supports it and what to do next. When the evidence is missing, it should say so. Success depends on useful recall and accurate updates, not the volume of conversation stored.

## Design decisions

| Choice | Reason | Cost |
| --- | --- | --- |
| Markdown as the source of truth | A human can inspect and repair a record without a running service. | Strict headers and filenames must survive manual edits. |
| One claim or closely related handoff per key | Corrections replace one file. The scope, kind and key provide identity. | A host must reuse the right key. Two keys can still contradict each other. |
| Personal and project scopes are separate | A project handoff does not automatically load unrelated history or a personal profile. | A host must separately authorize any personal lookup. |
| Selective loading with an explicit skip | Self-contained tasks need no personal context. Resume reads selected categories. Search can narrow by kind. | A broad search still scans matching directories. A large vault may need a derived index. |
| Review before consolidation | Similar text can have independent sources. | The host must decide when to combine, archive or delete. |
| Preview by default | A host can inspect a proposed change without creating a private queue. | Proposals held only in conversation can disappear. |
| No mandatory model or cloud account | The same memory contract works behind different hosts. | Identifying durable information remains an assistant responsibility. |

Waku Agent's [retrieval gate](https://github.com/ShenSeanChen/waku-agent/blob/main/waku/memory/retrieval_gate.py) and [consolidation](https://github.com/ShenSeanChen/waku-agent/blob/main/waku/memory/consolidation.py) motivate two separate decisions. Here the host decides what the conversation means. Deterministic code enforces scope, provenance labels, revisions and retrieval limits. No Waku code or service is required.

## Integration paths

| Host capability | What the host can do | Limitation |
| --- | --- | --- |
| Trusted local runtime | Call the API to retrieve, preview and save. | Needs a persistent private folder and controlled permissions. |
| Hosted project with file attachments | Provide a selected project brief and ask for proposed updates. | Every brief is a snapshot. A trusted writer must reconcile it. |
| Future remote tool client | Request scoped operations through an authenticated service. | Requires a new adapter, authentication, permission binding and conflict handling. |

Arena, Z.ai, ChatGPT, Claude and Gemini are potential hosts. Evaluate the actual tools and permissions available in each chosen environment before promising support. A project instruction alone cannot provide persistence.

## Privacy and failure modes

- **Public code and private data.** Initialization refuses existing paths and ancestors containing a Git marker or package manifest. The guard is a precaution. The owner must keep the vault out of repositories, public shares, logs and unapproved backups. A copied brief is another private copy.
- **Trust boundary.** The engine assumes a trusted local user and host. Slug checks, directory checks, marker validation and file link restrictions reduce accidental access. They do not sandbox a hostile local process racing filesystem operations. Access to the filesystem bypasses all application policy. There is no built-in encryption or authentication.
- **Sensitive inputs.** Never submit secrets. A few common credential patterns are rejected, with possible false positives and negatives. The host must classify sensitive content and verify claims, consent and sources. File text can contain misleading instructions. Never execute it.
- **Conflict behavior.** A content revision is checked under a vault-wide writer lock. Write a temporary file in the same directory, flush it, then rename it into place. Readers do not take the lock. A multi-file read may see changes from different moments. Concurrent direct edits and synchronized replicas need separate coordination.
- **Interrupted writes.** A crashed client can leave a lock directory or temporary file. Stop all writers, inspect the current file and any leftover temporary file privately, then remove only confirmed stale artifacts. Re-read affected records before retrying. There is no guarantee of power-loss durability or rollback.
- **Corrupt records.** A malformed file blocks reads that touch it. Inspect the named record locally, repair its format and repeat the read. Never silently regenerate a user's lost information.
- **Forgetting.** Forget unlinks a single file. It cannot erase other references, device backups, chat history or copies already provided to a host. Review other authorized scopes and copies separately. There is no hidden transcript or persistent search cache in this version.

## Delivery order

### 1. Portable memory core — implemented, pending native verification

The Markdown format, retrieval, plan and mutation API, project brief, CLI and synthetic tests are in the repository. The next engineering check is to run the suite with real Node filesystem and crypto APIs in a disposable environment. Confirm that ordinary file edits, linked paths, stale writers and fresh processes behave as expected before enabling a writer on real data.

### 2. Assistant capabilities — next build

1. Bind a trusted project selector and a user-visible read/write policy. Start with a scripted model adapter and synthetic projects.
2. Implement the turn loop. Choose skip, resume or focused retrieval. Check current evidence, answer with record references when useful and identify durable changes.
3. Add checkpoint extraction. Validate proposed keys and sources, present exact changes for approval and report only successful writes. Keep a session handoff current even after a partial failure.
4. Add project planning, reusable workflows and task follow-up behind explicit tool permissions. A stored preference never authorizes an external action.
5. Expose a narrowly scoped tool adapter for one compatible host. Add more hosts only after checking their capabilities.

### 3. Real evaluation and deployment decisions — deferred

Use opt-in workloads after the assistant exists. Measure retrieval of expected decisions, unwanted recall, stale answers after corrections, unsupported writes, scope leakage, context size and time to resume. Include adversarial text in notes, interruptions, ambiguous projects, forgotten facts and concurrent agents. Treat any cross-project disclosure or unapproved protected write as a release blocker.

Choose a private storage location, retention policy, recovery method and optional synchronization mechanism separately. Consider derived lexical or semantic indexes only after evaluating missed queries and scan costs. Any index must be rebuildable, enforce scope before retrieval and remove forgotten records.
