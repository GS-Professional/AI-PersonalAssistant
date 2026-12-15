#!/usr/bin/env node
'use strict';

const { initialize, execute } = require('../src/memory');

async function main() {
  const [root, scope, access, ...extra] = process.argv.slice(2);
  if (root === 'init' && scope && !access) {
    initialize(scope);
    return { status: 'initialized' };
  }
  if (!root || !scope || extra.length) {
    throw new Error('Usage: node bin/memory.js ABSOLUTE_VAULT SCOPE [preview|write|approved]');
  }
  let input = '';
  process.stdin.setEncoding('utf8');
  for await (const chunk of process.stdin) {
    input += chunk;
    if (input.length > 65536) throw new Error('Request too large');
  }
  let request;
  try {
    request = JSON.parse(input);
  } catch {
    throw new Error('Expected a single JSON request on stdin');
  }
  return execute({ root, scope, access }, request);
}

main().then(result => {
  process.stdout.write(result.markdown ?? (JSON.stringify(result) + '\n'));
}).catch(error => {
  // Avoid echoing system paths or raw input when reporting errors to a host.
  const message = error.code ? 'File operation failed: ' + error.code : error.message;
  process.stderr.write(JSON.stringify({ error: message }) + '\n');
  process.exitCode = 1;
});
