# A fictional two-session walkthrough

This example is for development only. It uses a temporary directory and fictional Atlas records. It needs no account, remote repository, model or synchronization service. The commands are shown for an optional local run from the source checkout.

## Session one

The user chooses CSV because the offline reader accepts it. The assistant verifies that the parser is still missing. These are two claims with different sources. Store the decision first and update the handoff last.

```sh
DEMO=$(mktemp -d)
VAULT="$DEMO/vault"
node bin/memory.js init "$VAULT"

node bin/memory.js "$VAULT" project:atlas write <<'JSON'
{
  "op": "put", "kind": "decision", "key": "export-format", "expected": null,
  "title": "Export format", "origin": "user", "source": "Fictional design review, item 3",
  "body": "Use CSV because the offline reader imports it directly."
}
JSON

node bin/memory.js "$VAULT" project:atlas write <<'JSON'
{
  "op": "put", "kind": "context", "key": "current", "expected": null,
  "title": "Offline reader handoff", "origin": "verified", "source": "Fictional review of parser checklist",
  "body": "Export choice recorded in decision/export-format. Next, implement the parser and verify quoted fields."
}
JSON
```

## A fresh session

```sh
echo '{"op":"recall","mode":"resume"}' | node bin/memory.js "$VAULT" project:atlas
echo '{"op":"recall","mode":"search","query":"offline"}' | node bin/memory.js "$VAULT" project:boreal
echo '{"op":"brief","mode":"resume"}' | node bin/memory.js "$VAULT" project:atlas
```

Atlas should return the handoff and decision in order. Boreal should return no items. The last call prints a dated Markdown selection without writing a file. Review all text before sharing it with any provider.

## A change of direction

The user switches to TSV. Read the original record and preview a correction plus a related task. This example intentionally stops at preview.

```sh
node - "$VAULT" <<'JS'
const { execute } = require('./src/memory');
const host = { root: process.argv[2], scope: 'project:atlas' };
const { item } = execute(host, { op: 'get', kind: 'decision', key: 'export-format' });
const changes = [
  {
    op: 'put', kind: item.kind, key: item.key, expected: item.revision,
    title: item.title, body: 'Use TSV for compatibility with the new reader.',
    origin: 'user', source: 'Fictional follow-up review, item 1'
  },
  {
    op: 'put', kind: 'task', key: 'verify-tabs', expected: null,
    title: 'Check tab escaping', body: 'Add a fixture with embedded tabs.',
    origin: 'proposal', source: 'Assistant suggestion for review'
  }
];
console.log(JSON.stringify(execute(host, { op: 'plan', changes }), null, 2));
JS
```

The decision needs approval. The task is a proposal and stays out of current recall even if saved. An authorized host submits the original individual change object, never the preview result. If another writer changes the decision, its revision must be read again. The example leaves only fictional data under the temporary directory printed by `echo "$DEMO"`.
