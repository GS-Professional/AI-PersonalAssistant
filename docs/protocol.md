# Memory API v1

Use Node.js 22+ and the standard library. All calls are synchronous. No host, model or background service starts when the module is imported.

## Host contract

```js
const { execute } = require('./src/memory');

function resumeAtlas(privateRoot) {
  const host = { root: privateRoot, scope: 'project:atlas' };
  return execute(host, { op: 'recall', mode: 'resume' });
}
```

`initialize(absolutePath)` creates a previously nonexistent directory under an existing parent, with a format marker. Only the host initializes storage. Nothing is created on import or on a read. See the [temporary example](walkthrough.md).

The host supplies an absolute root, one scope (`project:<slug>` or `personal`) and an access level. Never let a model supply these through command arguments. For an integration, bind them outside the model's tool schema. The CLI is a trusted operator interface.

| Host access | Result |
| --- | --- |
| `preview` (default) | Reads and previews only. Shows the previous and proposed values. |
| `write` | Allows routine project updates. Protected changes return a preview with `required: "approved"`. |
| `approved` | Allows the specific protected change submitted by the host. The host must verify consent. Validation and revision checks still apply. |

Protected changes include every personal write, preferences, workflows, changing existing decisions, requirements or overviews, promoting proposals, replacing user evidence with another origin, archive, restore and forget. Existing established content cannot be overwritten by a proposal. For an identical put with the correct revision the result is `unchanged`.

An access flag does not authenticate a person. A host must compare an approved request with the exact payload presented to the user, bind authorization to that one call and withhold unrestricted filesystem or shell access from untrusted clients.

## Commands

The CLI accepts one JSON object on stdin. Reads and mutations return one JSON result on stdout except for `brief`, which prints Markdown. Errors go to stderr with a nonzero exit. In the library, errors throw. Unknown request fields are rejected.

```text
node bin/memory.js init ABSOLUTE_NEW_DIRECTORY
node bin/memory.js ABSOLUTE_VAULT SCOPE [preview|write|approved]
```

| Operation | Request fields besides op | Behavior |
| --- | --- | --- |
| `skip` | none | No storage access. |
| `index` | optional kind | List scoped IDs from filenames, including archived and proposal IDs. |
| `get` | kind, key | Read an exact item with revision, or null. Includes noncurrent records. |
| `recall` | mode, optional query, kind, budget, limit | Return selected items, used size and count omitted. See modes below. |
| `brief` | same as recall except history | Project only. The library returns Markdown in the markdown field. |
| `review` | none | List pending proposal IDs, archived IDs and similar body groups. No mutations. |
| `plan` | changes | Preview up to 16 distinct changes. No writes even with approved access. |
| `put` | kind, key, expected, title, body, origin, source | Insert or update a single current record. |
| `archive`, `restore` | kind, key, expected | Change state in place. |
| `forget` | kind, key, expected | Remove that single file. No automatic cascade. |

Set `expected` to JSON null for creation. For an existing record, use the exact revision returned by a recent read. A missing or stale expected value is an error. Revisions are SHA-256 hashes of the serialized scope, ID and file text. They detect content changes including ordinary manual edits. They are neither signatures nor a history of prior versions.

A successful change returns `saved` with the new revision or `forgotten` with a null revision. Plans compute previews against current files independently. Invalid changes reject the plan. There is no bulk apply or cross-file transaction.

## Recall

- **resume** accepts budget and limit only. Priority runs from current context and overview through requirements, decisions, tasks and preferences. Within a kind, recent writes come first. Personal resume selects preferences only.
- **search** requires query keywords and accepts an optional kind. A distinct word hit on the key, kind or title scores three points. A body-only hit scores one. Nonmatching rows are omitted. This uses Unicode word extraction and case folding by lowercasing. It cannot infer semantic equivalence.
- **history** searches archived records and sessions. Both query and kind are optional. A previous value replaced by a put is unavailable unless deliberately recorded elsewhere.

All modes exclude proposals. Default limit is 8 items, range 1–50. Default budget is 6,000 UTF-16 code units, range 128–32,000, measured on the JSON items array including brackets and separators. The response envelope and brief framing are extra. This is a character budget, not a tokenizer. Records never get cut in half. Inspect `omitted` when a result seems incomplete. Use `get` for an oversized record.

## File layout and schema

Paths are relative to a private root. Each record has one stable ID, `kind/key`. The root marker is `.memory-v1`. The current index is derived from filenames to avoid stale copies.

| Location | Allowed kinds |
| --- | --- |
| `projects/<slug>/<kind>/<key>.md` | overview, context, requirement, decision, task, preference, knowledge, workflow, session |
| `personal/<kind>/<key>.md` | profile, goal, preference, knowledge, workflow, session |

Project slugs and keys use lowercase ASCII letters, digits and internal single hyphens, up to 64 characters. Reserved device names are rejected. Use `current` for overview and context. Avoid sensitive filenames. Keep completed tasks archived if they no longer belong in resume.

```markdown
# Export format

- Format: memory-v1
- State: active
- Origin: user
- Source: Atlas design review, item 3
- Updated: 2026-01-15T10:30:00.000Z

Use CSV because the offline reader imports it directly.
```

Retain the header order, blank lines and ISO UTC timestamp when hand-editing. State is active or archived. Origin is user, verified or proposal. Title and source are single lines of up to 120 and 160 code units. The Markdown body accepts up to 4,000. The header timestamp tracks the engine's last write. A manual editor can change it. Evidence dates belong in the source or body. Store concise source references without credentials or full chat logs.
