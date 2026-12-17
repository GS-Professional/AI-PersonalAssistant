# AI Personal Assistant 1.0.0

**Local release · 17 December 2026**

The package contains the assistant, memory engine, project instructions, documentation and synthetic tests. There is no account configuration, private memory or background service in the distribution.

## Check the package

Extract `AI-PersonalAssistant-1.0.0.zip` and enter the extracted folder. Use Python 3.10 or newer and Git with object format support on a POSIX system. The local filesystem must support advisory locks, hard links, atomic renames and directory sync. No third-party Python packages are required.

```sh
python3 pa.py --version
python3 pa.py doctor
python3 pa.py demo
```

`doctor` checks the packaged files against `SHA256SUMS` when present, then checks Git and a temporary directory. A source checkout without a manifest reports file presence only. Checksums help detect damage. They cannot authenticate a publisher. Check the ZIP digest against a trusted copy before running code.

`demo` uses a temporary fictional Atlas project. It approves only its built-in examples, records a decision and a correction, saves three connected tasks, performs an offline backup and restore, and opens a fresh session. Expect TSV in the current brief, CSV marked as superseded in history, and 40 minutes of proposed work in a 45-minute window. The example cleans up its temporary folder automatically. Both commands support `--json`.

## Choose an interface

The launcher forwards arguments to the same programs used throughout the documentation. Direct script commands still work. In the examples below, `$VAULT` refers to an explicitly selected private folder and `$OUT` to an existing directory outside Git and the software tree.

| Command | Purpose |
| --- | --- |
| `python3 pa.py mem --help` | Initialize or manage a separate memory folder with the [engine](docs/commands.md). |
| `python3 pa.py chat --root "$VAULT" --project atlas --context work` | Start an [interactive session](docs/session.md). |
| `python3 pa.py assistant --root "$VAULT" --project atlas --context work brief` | Get structured evidence for a trusted local host. |
| `python3 pa.py handoff --help` | Exchange selected evidence and [review proposed notes or plans](docs/continuity.md). |
| `python3 pa.py mcp --help` | Configure the [local stdio adapter](docs/portability.md#optional-local-mcp-host). |
| `python3 pa.py calendar --help` | Preview [offline calendar exports](docs/calendar.md). |
| `python3 pa.py vault --help` | Check, back up, verify or restore a complete private folder. |
| `python3 pa.py package "$OUT"` | Build a new distribution from the fixed list in [release.py](release.py). |

For a longer walkthrough, start with [the fictional project](docs/workflows.md). Keep private folders outside the software and all public repositories. Use separate folders when you need isolation between projects. Profiles control preferences, while other project files and the inbox are shared.

## Existing memory folders

1. Finish any interrupted save with the same trusted engine that started it. Read [the recovery procedure](docs/recovery.md) first.
2. Close other writers. Retain a verified private backup and check the folder with `python3 pa.py vault check "$VAULT"`. Inspect any differences in the embedded engine or policy before relying on them.
3. Run `python3 pa.py mem --root "$VAULT" lint`. For legacy oversized subjects, review [page organization](docs/commands.md#large-subjects). Resolve any ignored Markdown files and Git path overrides.
4. Use this release's trusted scripts with `--root` for all future writers. Previous embedded scripts may predate page markers and task duration fields. No automatic migration, policy overwrite, network fetch or remote creation occurs.

Approved progress and next-action updates can replace a single earlier entry in the same slot. The preview shows both versions. Ambiguities still require review. Archiving retains the record in history. Backups include every reachable commit and are unencrypted. A project attachment and a complete backup serve different audiences.

## Reproduce the checks

```sh
python3 -m unittest discover -s tests -v
OUT=$(mktemp -d)
python3 pa.py package "$OUT"
```

The builder verifies the ZIP entries before publishing a new file. It uses fixed timestamps, permissions, entry order and uncompressed content. It refuses existing outputs. The same included file bytes produce the same archive. Additional local files, hidden directories and credentials are excluded by the allowlist. Only build from reviewed source files.

The [verification matrix](README.md#verification) covers synthetic folders, interrupted saves, fresh clones, fixture-based provider responses, local MCP pipes and calendar serialization. External product behavior, personal workloads and long-term retention on real devices require separate evaluation. A hosted chat receiving a Markdown attachment sees a saved snapshot. A trusted writer must review and commit returned changes locally.
