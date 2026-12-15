# AI-PersonalAssistant

An assistant should be able to pick up a project in a fresh conversation, explain a previous decision and say when the answer is missing. The first component is **mem**, a portable Markdown memory engine for one person using multiple AI agents.

[Agent instructions](SYSTEM.md) · [Command reference](docs/commands.md) · [Design decisions](docs/design.md) · [Synthetic tests](tests/test_memory.py)

## What it remembers

Suppose Atlas used CSV because an offline reader needed it. The reader changes and the user selects TSV. A new session should retrieve TSV, the reason and the source. An explicit history query should still find the old CSV decision. A suggestion to try XML stays out of normal recall until the user accepts it.

| Question | Where the assistant looks |
| --- | --- |
| How should I explain this at work? | The selected work SOUL |
| What is left on Atlas? | Active blocks in `projects/atlas.md` |
| What did we use before? | Linked decisions via `search --history` and `show` |
| Do we know the user's address? | If there is no evidence, say it is not stored |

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
    H -->|Yes| I["Capture inbox notes"]
    I --> J["Review a consolidation plan"]
    J --> K["Validate and commit locally"]
    H -->|No| L["Leave files unchanged"]
```

A subject is one readable file with addressable blocks. Each block has a permanent ID, source, confidence, status and dates. The command-line tool serializes writes with a folder lock and records changes in local Git. Forgetting moves a block to the archive with its reason. The working tree and Git history retain it.

## Code and data stay separate

This is the **public source repository**. It ships the tool and policy. The optional initialization command creates a separate local Git folder outside the source checkout. It copies the executable and policy, seeds empty profiles, index and inbox, and configures no remote. Never put actual memory in this project, its examples, test fixtures, issues or pull requests.

**Requirements** — Python 3.10+, Git and a POSIX filesystem with advisory file locks. No third-party Python dependencies, hosted service, model credentials or database.

To check the project in an isolated development environment, run the synthetic suite. It creates temporary Git repositories and discards them afterwards.

```sh
python3 -m unittest discover -s tests -v
```

## Delivery stages

| Stage | Scope | Status |
| --- | --- | --- |
| Memory engine | Files, IDs, contexts, explicit capture, reviewed consolidation, history, maintenance and regression checks | Implemented, experimental |
| Assistant | Automatic tool selection, evidence-backed answers, proposals, consent and task workflows | Planned |
| Real evaluation | User-approved workloads, cross-agent handoff, missed memories and privacy review | Deferred |
| Integrations | Private synchronization, optional MCP access and provider-specific adapters | Deferred |

A file-capable agent can use the protocol today if it can run the tool in a trusted private environment. Hosted chat project uploads are snapshots. No automatic write-back, synchronization or assistant runtime is included.

The earlier JavaScript prototype is preserved at [52945e7](https://github.com/GS-Professional/AI-PersonalAssistant/tree/52945e714ecc7b04f504d315a710eab53ff21024). Its storage format differs from this implementation. The design draws on [Waku Agent](https://github.com/ShenSeanChen/waku-agent) for selective retrieval and batched consolidation.
