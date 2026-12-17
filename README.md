# AI Personal Assistant

**Pick up a project in a fresh conversation, with the decisions, evidence and next steps intact.**

AI Personal Assistant keeps long-term memory in a folder of Markdown files you control. It can answer questions from saved records, plan work around dependencies and prepare updates for review. A different assistant can continue from a small project handoff.

**[Local release 1.0.0](RELEASE.md)** · Python 3.10+ · Git · POSIX · Offline by default · Standard library only

[What it does](#what-it-does) · [Architecture](#architecture) · [Try it locally](#try-it-locally) · [Implementation status](#implementation-status) · [Verification](#verification)

> **This repository contains the software.** Personal memory lives in a separate private folder. The project ships with fictional examples and creates no remote, account connection or background sync.

## What it does

Imagine a project called **Atlas**. You chose CSV because an offline reader needed it. Later you switched to TSV because some fields contain commas. The parser is ready, but the tests need a fixture.

| In a new conversation | What the assistant can recover |
| --- | --- |
| “Where were we on Atlas?” | The saved goal, progress, blocker and next action, with record IDs. |
| “Why did we choose TSV?” | The current decision and the reason you gave. |
| “What did we do last session?” | Changes saved at that checkpoint, with citations and warnings if a decision changed later. |
| “What did we use before?” | The superseded CSV decision, clearly marked as history. |
| “What should I work on next?” | A ready task, ranked using saved priorities, deadlines and prerequisites. |
| “I have 45 minutes, what can I do?” | A sequence of estimated tasks that fit, with dependencies and time left over. |
| “Prepare me for Exports.” | The current task, its direct prerequisites and potentially relevant project decisions. |
| “What is my home address?” | If the folder has no evidence, the assistant says so. |

The assistant remembers what you choose to save. It does not record entire conversations. You can inspect the evidence, correct a claim, review a proposed change or discard it.

### Everyday features

| Capability | Try in a session | Guide |
| --- | --- | --- |
| Resume work and check evidence | `continue`, `/search exports`, `/history CSV` | [Sessions](docs/session.md) |
| Start with a project briefing | `load memory`, `/brief`, `/prepare Exports` | [Project workflows](docs/workflows.md#resume-in-a-fresh-chat) |
| Save a connected plan in one review | `/step`, `/review`, `/save` | [Work plans](docs/workflows.md#start-a-project) |
| Fit tasks into available time | `/estimate ID 20`, `/schedule 45` | [Scheduling](docs/workflows.md#how-a-schedule-is-built) · [Calendar export](docs/calendar.md) |
| See what changed in the project | `/changes`, `/changes FULL_REVISION` | [Project changes](docs/session.md#project-changes) |
| Look back at a saved session | `/sessions`, `/session yesterday` | [Session history](docs/session.md#session-history) |
| Plan around blockers | `/next`, `/plan`, `/trace Release`, `/impact Parser` | [Planning](docs/planning.md) · [Task dialogue](docs/dialogue.md) |
| Manage commitments | `/today`, `/week`, `/followups`, `/goals` | [Daily planning](docs/daily.md) |
| Recall people, preferences and procedures | `/recall maya`, `/links`, `/timeline ID` | [Personal memory](docs/personal.md) |
| Organize captured notes | `/inbox`, `/consolidate 1 3`, `/review` | [Inbox review](docs/consolidation.md) |
| Find old or conflicting claims | `/health`, `/audit`, `/related ID` | [Memory quality](docs/quality.md) |
| Continue with another assistant | `/handoff`, `/handoff --page 2` | [Project transfer](docs/continuity.md#share-one-project) |

## Architecture

The assistant reads from one private memory folder. Questions leave the folder unchanged. To save an edit, the user reviews the proposal and the engine checks that the folder is still at the reviewed revision.

![Architecture. A session retrieves evidence for answers or reviews edits before committing them to the private Markdown folder.](docs/architecture.svg)

<details>
<summary>View the architecture in Mermaid</summary>

```mermaid
graph TD
    A["Project session"] --> B["Question"]
    A --> C["Selected notes"]
    B --> D["Retrieve relevant records"]
    D --> E["Answer with evidence"]
    C --> F["Check for conflicts"]
    F --> G["Review proposed changes"]
    G --> H["Cancel and keep saved memory"]
    G --> I["Approve and check revision"]
    I --> J["Commit Markdown files to Git"]
```

</details>

### How the code fits together

| Layer | Implementation | Responsibility |
| --- | --- | --- |
| Session | [agent.py](agent.py) · [assistant.py](assistant.py) | Bind a project and context, route questions, assemble evidence and coordinate review. |
| Memory engine | [mem](mem) · [SYSTEM.md](SYSTEM.md) | Parse Markdown, validate IDs and history, enforce budgets, serialize writes and record Git commits. |
| Capture and review | [extraction.py](extraction.py) · [consolidation.py](consolidation.py) | Filter selected excerpts, classify supported statements, compare existing records and retain unresolved captures. |
| Recall and quality | [personal.py](personal.py) · [quality.py](quality.py) | Rank keyword matches, follow approved links and flag possible contradictions or stale facts. |
| History and recovery | [episodes.py](episodes.py) · [vault.py](vault.py) | Reconstruct saved sessions from Git and verify offline backups in a separate checkout. |
| Planning | [planning.py](planning.py) · [daily.py](daily.py) · [dialogue.py](dialogue.py) | Resolve prerequisites, rank ready work, track goals and interpret supported English task requests. |
| Work sessions | [workplan.py](workplan.py) · [routines.py](routines.py) · [calendar_export.py](calendar_export.py) | Validate multi-step plans, build project briefs, schedule estimated tasks and export reviewed calendar files. |
| External interfaces | [handoff.py](handoff.py) · [mcp_server.py](mcp_server.py) · [providers.py](providers.py) | Export a project snapshot, serve local MCP tools or optionally request model assistance. |

### Inside the private folder

Each subject has a Markdown file. A claim has a heading, a short body and a metadata comment with a stable ID, source, confidence, dates and status. A correction can link a new claim to its predecessor. Ordinary recall uses current evidence and excludes unconfirmed AI suggestions.

| Files | Scope and purpose |
| --- | --- |
| `SOUL.md`, `GOALS.md`, `contexts/<name>/` | Separate default, work and personal profiles and goals. `--context` selects one. |
| `projects/<name>.md` | Project state, decisions, tasks, dependencies and deadlines. |
| `people/`, `knowledge/`, `workflows/` | Shared subject files for people, reusable facts and procedures. |
| `links/<project>.md` or its context variant | Approved connections between specific record versions. |
| `INDEX.md`, `inbox.md` | Generated startup map and shared queue of explicitly captured notes. |
| `sessions/`, `archive/` | Dated summaries and retired records, available for explicit history lookups. |

**Loading limits.** The engine allows 400 UTF-8 bytes each for the visible profile and compact index, 2,000 per subject page and 1,000 per engine search page or individual block view. Large projects keep a single Markdown file. Reviewed saves insert page breaks between complete records. The tools can scan files locally while returning only selected evidence. [See a complete block and the design choices](docs/design.md).

**Write guarantees.** One writer at a time per working folder. The assistant checks the reviewed revision again under a lock and refuses stale approvals. Forgetting archives a record with its reason. Earlier Git commits and copies still contain it. Separate clones need an explicit handoff between writers.

**Interrupted save?** Run `mem recover` in the private folder to inspect the pending update. After review, the engine can finish the original save or recognize that Git already recorded it. Conflicting edits stop recovery. [Recovery guide](docs/recovery.md)

## Try it locally

From the extracted package or repository root, run the built-in example. It uses fictional data in a temporary directory and requires no account or existing memory folder.

```sh
python3 pa.py doctor
python3 pa.py demo
```

The demo saves a decision, replaces it, restores the project into a fresh folder and checks the resulting handoff and schedule. See [release notes and the command launcher](RELEASE.md) for package verification, upgrades and rebuilds.

### Interactive example

Use Python 3.10 or newer, Git and a POSIX filesystem with advisory locks. Run these commands from the source checkout in an interactive terminal. The example creates a disposable Git folder outside the checkout.

```sh
DEMO=$(mktemp -d)
python3 mem init "$DEMO/memory"
python3 agent.py --root "$DEMO/memory" --project atlas --context work
```

**1. Stage fictional information.** Enter each line at the session prompt.

```text
/note Our goal is offline reading.
/note We chose CSV for exports because readers support it.
/note Parser tests are blocked on a missing fixture.
/note Task: Documentation — Explain file formats.
/review
```

**2. Save one checkpoint.** Inspect the proposed records. Enter `/save` and type `SAVE` at the separate confirmation prompt. Then enter `/quit`. To abandon the draft instead, use `/discard`.

**3. Start fresh.** Run the following in the same shell.

```sh
python3 agent.py --root "$DEMO/memory" --project atlas --context work
```

```text
continue
What is blocked and why did we choose CSV?
/next
/health
/handoff
```

The answer should identify the missing fixture and cite the CSV decision. Documentation is ready to start. Use `/help` for session commands or see the [engine command reference](docs/commands.md).

**4. Check what changed.** Stage `/note We switched to TSV for exports because tabs preserve commas.` Review the replacement with `/review`, then use `/save` and confirm. Enter `/changes` to see the new TSV decision and its ID. Use `/history CSV` to inspect the earlier choice.

### From a plan to a work session

Suppose you have 45 minutes and these three tasks. The assistant schedules the first two in order and leaves five minutes free. Testing can start once the export succeeds and you have time for it.

| Task | Estimate | Required work | Proposed timing |
| --- | ---: | --- | --- |
| Prepare sample data | 15 min | None | Minutes 0–15 |
| Write the export routine | 25 min | Sample data | Minutes 15–40, conditional on the sample being ready |
| Verify the round trip | 20 min | Export routine | Deferred |

Follow the [complete example](docs/workflows.md) to create the tasks in one checkpoint and ask for a schedule in a fresh conversation. The assistant uses saved estimates, leaves unknown durations out and keeps proposed work separate from confirmed completion. [Calendar export](docs/calendar.md) creates a private file after preview. It never connects to an account.

## Using other assistants

For a chat that accepts files, create [one Markdown attachment](docs/continuity.md) from the saved demo. It contains project instructions, one page of cited evidence and a blank return packet. Check its contents before uploading it.

```sh
umask 077
EXCHANGE=$(mktemp -d)
python3 handoff.py --root "$DEMO/memory" --project atlas --context work bundle > "$EXCHANGE/atlas.md"
```

Choose specific records with repeated `--id ID` options or focus on one task with `--task TITLE`. Ask the receiving assistant to return proposed notes or a [connected task plan](docs/workflows.md#return-a-proposed-plan). Check them locally before confirming the save. A stale revision blocks the import.

| Environment | What works today | How changes return |
| --- | --- | --- |
| Local agent or trusted host | [Python session](docs/session.md#host-api) or [structured CLI](docs/assistant.md) | The host presents a preview and submits an approved checkpoint. |
| Chat with project files | Attach the reviewed bundle or provide a snapshot with [separate instructions](PROJECT_INSTRUCTIONS.md). | Bring the proposed notes packet back for local review. Uploaded copies are snapshots. |
| MCP-capable client | [Local stdio server](docs/portability.md#optional-assistant-tools) exposes project recall, search, planning and optional assistant tools. | Optional draft packets only. The server has no save tool. |
| Optional model API | [Adapters](docs/providers.md) for OpenAI, Anthropic, Gemini, Z.ai, DeepSeek, Ollama and compatible endpoints. | Models can select evidence or label staged excerpts. Approval and writes stay local. |

**Privacy boundaries.** Contexts select profiles. Projects, shared subjects and the inbox remain visible across contexts. Use separate folders for strict separation. Review exports before sharing. A configured model can receive questions, project evidence or selected notes. Filters can miss sensitive information. Keep credentials out of memory.

**Private backups.** [Back up, verify and restore](docs/continuity.md#protect-a-private-folder) the entire folder offline with `vault.py`. The Git bundle is unencrypted and includes every project, profile and reachable commit. Keep it private.

## Implementation status

**Version 1.0.0 implements the local memory and assistant workflows.** The table separates verified local features from areas that still need real-world evaluation.

| Area | Implemented | What still needs verification or development |
| --- | --- | --- |
| Memory engine | Markdown records, IDs, contexts, locking, paged subjects, lint, maintenance and interrupted-save recovery | Storage failure, long-lived folders and handoffs between machines |
| Retrieval | Scoped keyword search, cited answers, linked recall, project changes and dated session reconstruction | Measure missed evidence and wrong matches on diverse collections |
| Saving | [Conversation drafts](docs/conversation.md), selected inbox filing, duplicate checks and approval | Measure missed facts, false conflicts and classification mistakes |
| Personal assistant | Task dialogue, connected plans, standups, time budgets, recurring work, daily views and goal tracking | Evaluate recommendations against real schedules |
| Portability | Task handoffs, notes and plan packets, MCP tools, iCalendar files and offline restores | Verify end-to-end handoffs with live clients and calendar apps |
| Models | Optional planner and classifier adapters with simulated responses | Verify provider behavior, latency, cost and data handling |
| Distribution | [Command launcher](pa.py), environment check, disposable demo and reproducible ZIP with checksums | Evaluate additional operating systems and filesystems |

**Outside the current build** are automatic private sync, direct hosted-account connections and background capture. Keyword retrieval remains the baseline. Revisit semantic search when measured misses justify the added complexity.

## Verification

Run the synthetic suite from the repository root.

```sh
python3 -m unittest discover -s tests -v
```

The suite includes **251 tests** using temporary folders and simulated providers.

| Checks | Coverage |
| --- | --- |
| [Cold recall](tests/test_recall.py) | 20 cases against a fresh clone covering current decisions, history, missing evidence and project isolation |
| [Large projects](tests/test_scale.py) | 512 tasks across 22 saves, ID coverage after restore, keyword ranking and multilingual page boundaries |
| [Session history](tests/test_episodes.py) | Earlier versions, superseded decisions, archived records and missing revisions |
| [Private transfers](tests/test_vault.py) | Restored Git history, checksum failures, unsafe destinations, incompatible contents and interrupted saves |
| [Work plans](tests/test_workplan.py) | Single-commit task graphs, cross-project isolation, focused handoffs, MCP pipes and approval checks |
| [Assistant workflows](tests/test_routines.py) | Project briefings, 100 generated dependency graphs, scheduling limits and calendar export |
| [Inbox review](tests/test_consolidation.py) | Cancellation, stale approvals, conflicts and duplicate captures |
| [Project changes](tests/test_changes.py) | Revision comparisons, incomplete history and archived content |
| [Save recovery](tests/test_recovery.py) | Process exits before, during and after a save, interrupted retries and conflicting edits |
| [Release checks](tests/test_release.py) | Fresh extraction, repeatable builds, launcher commands, ignored files, Git isolation and task history |

## Background

[Waku Agent](https://github.com/ShenSeanChen/waku-agent) inspired selective retrieval and batched consolidation. The [earlier JavaScript prototype](https://github.com/GS-Professional/AI-PersonalAssistant/tree/52945e714ecc7b04f504d315a710eab53ff21024) remains available in Git history and uses a different storage format.
