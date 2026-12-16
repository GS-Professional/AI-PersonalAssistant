# AI-PersonalAssistant

Resume a project in a fresh conversation, check the reason behind a decision and track what remains open. **mem** stores portable Markdown records. **assistant.py** selects evidence, tracks tasks and prepares changes for review. **agent.py** connects these operations in a multi-turn session. All three run locally with Python and Git.

[Agent session](docs/session.md) · [Task planning](docs/planning.md) · [Daily briefing](docs/daily.md) · [Memory review](docs/quality.md) · [Optional models](docs/providers.md) · [Conversation drafts](docs/conversation.md) · [Project assistant](docs/assistant.md) · [Agent instructions](SYSTEM.md) · [Command reference](docs/commands.md) · [Design decisions](docs/design.md) · [Synthetic tests](tests/test_memory.py)

**Continue in another assistant.** Use the [project instructions](PROJECT_INSTRUCTIONS.md) with a reviewed Markdown handoff or the optional local MCP server. A new conversation can pick up the saved goal, blockers, decisions and next action. It can return notes for local approval. [See the handoff guide](docs/portability.md).

## What it remembers

**Connect personal memory to a project.** A local session can remember a preference, a person's schedule or a reusable procedure. Ask “What do you remember about Maya?” to see matching records and any connections you approved. The [personal memory guide](docs/personal.md) explains which files are shared, how to correct a claim and how to inspect earlier decisions.

Suppose Atlas used CSV because an offline reader needed it. The reader changes and the user selects TSV. A new session should retrieve TSV, the reason and the source. An explicit history query should still find the old CSV decision. A suggestion to try XML stays out of normal recall until the user accepts it.

| Question | Where the assistant looks |
| --- | --- |
| How should I explain this at work? | The selected work SOUL |
| What is left on Atlas? | Active blocks in `projects/atlas.md` |
| What did we use before? | Linked decisions via `search --history` and `show` |
| Do we know the user's address? | If there is no evidence, say it is not stored |

## One assistant session

With a fictional, previously initialized folder, start a session in the work context.

```sh
python3 agent.py --root "$VAULT" --project atlas --context work
```

Ask “What is blocked and why did we choose CSV?” The local planner can look up tasks and decisions in a single turn. Use `/note` to stage a change, `/review` to inspect it and `/save` to request confirmation. A new conversation can pick up the approved changes with `continue`.

[Walk through a temporary project](docs/session.md#try-a-fictional-handoff) · [See the session tests](tests/test_agent.py)

**Ask about work by name.** Try “What is blocking Release?” or “What would finishing Fixtures unblock?” Then say “Follow up on it tomorrow” to stage a change. Use `/focus` to compare the two highest-ranked ready tasks across selected projects. [See a complete conversation](docs/dialogue.md#try-a-release-plan).

**What should I work on next?** If a high-priority release needs a parser and the parser needs sample files, `/next` can recommend collecting the samples first. It explains the dependency and cites the saved records. Use `/plan` to see what can start, what is waiting and which tasks need clarification. [Try the planning example](docs/planning.md#example-handoff).

**Plan my day.** Use `/today` for up to three ready tasks across selected projects. Use `/attention` for upcoming work due today, missed dates and blockers. A session can read additional projects with `--include-project` while keeping edits in its primary project and selected goal context. [See a two-project example](docs/daily.md#how-the-shortlist-works).

**What needs a follow-up?** Set a check-in independently of a deadline. The optional startup briefing names the first check due. Use `/week` for the next seven days and overdue work, and `/goals` for personal targets. A [recurring task](docs/daily.md#recurring-tasks) advances only when you approve its completion.

**Can I trust this answer?** If two records give different timeouts for the same reader, `/audit` can show the conflicting values side by side. Use `/related ID` to inspect dependencies, sources and shared terms. [Review and consolidate records](docs/quality.md) after checking the evidence.

**Offline by default.** The optional [model adapters](docs/providers.md) let you delegate evidence selection, classification of staged excerpts at review, or both. An external provider can see the data for the selected role. The session constructs answers from local records and keeps approval and Git writes local. Use `/local` to disable model calls for the rest of a session.

For a host that manages its own conversation, individual commands remain available.

```sh
python3 assistant.py --root "$VAULT" --project atlas --context work resume
python3 assistant.py --root "$VAULT" --project atlas --context work ask "Why did we choose TSV?"
python3 assistant.py --root "$VAULT" --project atlas --context work tasks
```

The assistant quotes matching blocks with their IDs. At session close, a trusted host can submit selected user notes or structured events. The assistant can draft changes locally or use a host model to label the original excerpts. A replacement requires the active ID. If the same title already has a different value, the assistant flags the conflict for review. Nothing is saved during a lookup or preview.

[Try a fictional conversation](docs/conversation.md#local-example) · [Review a structured checkpoint](docs/assistant.md#review-a-session-checkpoint) · [Conversation tests](tests/test_extraction.py)

## How it works

```mermaid
flowchart TD
    A["Load selected SOUL and index"] --> B{"Need earlier context?"}
    B -->|No| C["Answer from the request"]
    B -->|Yes| D["Read one subject"]
    D --> E{"Enough evidence?"}
    E -->|Yes| F["Answer with block IDs"]
    E -->|No| G["Search and inspect a block"]
    G --> F
    C --> H{"Save requested?"}
    F --> H
    H -->|Yes| I["Draft from selected notes"]
    I --> J["Review a consolidation plan"]
    J --> K["Validate and commit locally"]
    H -->|No| L["Leave files unchanged"]
```

A subject is one readable file with addressable blocks. Each block has a permanent ID, source, confidence, status and dates. The command-line tool serializes writes with a folder lock and records changes in local Git. Forgetting moves a block to the archive with its reason. The working tree and Git history retain it.

## Code and data stay separate

This is the **public source repository**. It ships the memory engine, assistant and policy. The optional initialization command creates a separate local Git folder outside the source checkout. It copies the executable and policy, seeds empty profiles, index and inbox, and configures no remote. Never put actual memory in this project, its examples, test fixtures, issues or pull requests.

**Requirements** — Python 3.10+, Git and a POSIX filesystem with advisory file locks. The default mode requires no third-party Python packages, hosted service, model credentials or database.

To check the project in an isolated development environment, run the synthetic suite. It creates temporary Git repositories and discards them afterwards.

```sh
python3 -m unittest discover -s tests -v
```

## Delivery stages

| Stage | Scope | Status |
| --- | --- | --- |
| Memory engine | Files, IDs, contexts, explicit capture, reviewed consolidation, history, maintenance and regression checks | Implemented, experimental |
| Project assistant | Rule-based routing, evidence-backed answers, project tasks, questions and reviewed checkpoints | Implemented, experimental |
| Conversation drafts | Local classification, evidence references, optional host model labels and terminal approval | Implemented, experimental |
| Agent session | Multi-step retrieval, cited answers, conflict resolution and reviewed saves | Implemented, experimental |
| Project planning | Local task ranking, prerequisites, blocked work, unfinished counts and reviewed settings | Implemented, synthetic checks only |
| Daily planning | Cross-project shortlist, task deadlines, context-specific goals and attention checks | Implemented, synthetic checks only |
| Commitments | Follow-ups, recurring tasks, seven-day agenda, measurable goal progress and target dates | Implemented, synthetic checks only |
| Task dialogue | English task requests, contextual references, prerequisite and impact traces, personalized focus recommendations | Implemented, synthetic checks only |
| Personal memory | Local profile and subject edits, approved connections, linked recall and version history | Implemented, synthetic checks only |
| Memory review | Conflict and duplicate checks, related records, reviewed archival, freshness and cold recall checks | Implemented, synthetic checks only |
| Model adapters | OpenAI, Anthropic, Gemini, Z.ai, DeepSeek, Ollama and compatible Chat Completions endpoints | Implemented, synthetic checks only |
| Agent portability | Project instructions, revision-bound Markdown handoffs, reviewed return packets and local MCP tools | Implemented, synthetic checks only |
| Live provider evaluation | Check model behavior, latency, costs and retrieval quality on authorized fixtures | Deferred |
| Real evaluation | User-approved workloads, cross-agent handoff, missed memories and privacy review | Deferred |
| Integrations | Private synchronization and live hosted project connections | Deferred |

A file-capable agent can use the protocol today if it can run the tool in a trusted private environment. This project treats hosted chat uploads as snapshots. Calling a model API does not connect a hosted chat account, capture background activity or synchronize the memory folder.

The earlier JavaScript prototype is preserved at [52945e7](https://github.com/GS-Professional/AI-PersonalAssistant/tree/52945e714ecc7b04f504d315a710eab53ff21024). Its storage format differs from this implementation. The design draws on [Waku Agent](https://github.com/ShenSeanChen/waku-agent) for selective retrieval and batched consolidation.
