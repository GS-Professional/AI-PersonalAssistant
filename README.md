# AI-PersonalAssistant

**A portable memory layer for AI assistants.** Pick up a project in a fresh chat with its goal, decisions, evidence, blockers and next action. Keep the underlying knowledge readable as ordinary Markdown.

**Stage 1 · Memory engine** — experimental, dependency-free Node.js library and CLI. This public repository contains source, protocol, documentation and fictional examples. Runtime data belongs in a separate private directory. Nothing here connects an account, watches chats or synchronizes files.

## What a fresh conversation should know

Imagine two projects, Atlas and Boreal. Both have an export feature. In Atlas the user chose CSV for offline use. A model suggested XML. In Boreal the team chose JSON.

| Request in Atlas | Expected behavior |
| --- | --- |
| “Continue where we left off.” | Load the current handoff, project goal and relevant open work. |
| “Which export format did we choose?” | Return CSV with the source of the choice. Keep the XML suggestion and Boreal's JSON choice out of the answer. |
| “Switch Atlas to TSV.” | Preview a revision of the same decision. Require approval for the change. |
| “What was the old rationale?” | Search an intentionally retained historical note if one exists. A replacement alone keeps no old copy. |

The host AI interprets the request. The engine handles scoped storage, retrieval, revisions and update policy. The [agent protocol](SYSTEM.md) describes how they work together.

## Architecture

```mermaid
flowchart TD
    A["Host selects one authorized scope"] --> B{"Does this turn need memory?"}
    B -->|No| C["Skip"]
    B -->|Yes| D["Resume or search"]
    D --> E["Bounded context with sources"]
    E --> F["Host answers or does work"]
    F --> G{"Durable change?"}
    G -->|Yes| H["Preview changes"]
    G -->|No| I["Finish"]
    H --> J{"Authorized and revision current?"}
    J -->|Yes| K["Replace one Markdown file"]
    J -->|No| L["Review or reload"]
```

| Component | Responsibility |
| --- | --- |
| [Agent protocol](SYSTEM.md) | Decide when to retrieve, what to remember and how to handle corrections. |
| [Memory API](src/memory.js) | Preview a checkpoint, enforce update policy, apply one change. |
| [Record format](src/record.js) | Validate keys, Markdown and provenance. Compute content revisions. |
| [Retrieval](src/recall.js) | Rank whole records within a scope and report duplicates for review. |
| [Folder adapter](src/folder.js) | Validate the vault, serialize cooperating writers and replace files. |
| [Project brief](src/brief.js) | Produce a read-only Markdown selection for a host with file uploads. |

## Using the project

The target runtime is Node.js 22 or newer. No model account, API key, package installation or personal setup is needed to run the synthetic tests.

```sh
node --test
```

[Walk through a fictional project](docs/walkthrough.md) · [Read the command reference](docs/protocol.md) · [Review the design and roadmap](docs/design.md)

## Implementation status

- [x] Separate project and personal scopes, editable Markdown and an on-demand index
- [x] Current handoff, scoped keyword search, explicit history and read-only project briefs
- [x] Source attribution, proposal isolation, previews, stale edit detection and explicit forgetting
- [x] Synthetic tests for the memory contract
- [ ] Assistant runtime that interprets conversations and calls the memory tools
- [ ] Permission-bound adapters for agents and hosted projects
- [ ] Real-workload evaluation and optional private synchronization

A host with tools can call the engine. An upload-only project can use a snapshot and return proposed changes. Live updates require an authorized writer. No provider integration is assumed.

## Project boundary

Keep private memory, credentials, chat exports, generated briefs and test runs with real data out of this repository, including its issues and pull requests. See [privacy and failure modes](docs/design.md#privacy-and-failure-modes).

## Inspiration

[Waku Agent](https://github.com/ShenSeanChen/waku-agent) illustrates how to separate the decision to retrieve memory from the decision to consolidate it. This project applies those ideas to user-editable files with explicit project boundaries. Waku is a design reference and is not required at runtime.
