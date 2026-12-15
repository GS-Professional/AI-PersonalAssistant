'use strict';

const { check, fields, identity, validateContent, encode, revision } = require('./record');
const { recall, review } = require('./recall');
const { brief } = require('./brief');
const { initialize, withFolder } = require('./folder');

const operations = ['put', 'archive', 'restore', 'forget'];
const ordinary = ['context', 'task', 'session', 'knowledge', 'overview', 'requirement', 'decision'];

function change(store, scope, request, access) {
  const { op, kind, key, expected } = request;
  const contentKeys = op === 'put' ? ['title', 'body', 'origin', 'source'] : [];
  fields(request, ['op', 'kind', 'key', 'expected', ...contentKeys]);
  const id = identity(store.kinds, kind, key);
  const before = store.read(kind, key);
  check(expected === (before?.revision ?? null), 'Revision conflict. Read the record again.');
  check(before || op === 'put', 'Record missing');

  let after = null;
  if (op === 'put') {
    check(!before || before.state === 'active', 'Restore archived memory first');
    const content = validateContent(request);
    check(!before || before.origin === 'proposal' || content.origin !== 'proposal',
      'Keep a proposal separate from established memory');
    if (before && Object.keys(content).every(name => before[name] === content[name])) {
      return { status: 'unchanged', id, revision: before.revision };
    }
    after = { ...content, state: 'active' };
  } else if (op !== 'forget') {
    const state = op === 'archive' ? 'archived' : 'active';
    check(before.state !== state, 'Record already in requested state');
    after = { ...before, state };
  }

  // Input provenance is a host assertion. It is never a grant of permission.
  const needsApproval = scope === 'personal' || op !== 'put' || !ordinary.includes(kind)
    || (before && before.origin === 'proposal' && after.origin !== 'proposal')
    || (before && before.origin === 'user' && after.origin !== 'user')
    || (before && ['decision', 'requirement', 'overview'].includes(kind));
  const required = needsApproval ? 'approved' : 'write';
  if (access === 'preview' || (needsApproval && access !== 'approved')) {
    return { status: 'preview', required, id, before, after };
  }
  const text = after ? encode({ ...after, updated: new Date().toISOString() }) : null;
  store.write(kind, key, text);
  return { status: op === 'forget' ? 'forgotten' : 'saved', id,
    revision: text === null ? null : revision(scope, id, text) };
}

// Plan a checkpoint against current files without persisting a queue of private data.
function plan(store, scope, request) {
  fields(request, ['op', 'changes']);
  check(Array.isArray(request.changes) && request.changes.length <= 16,
    'Expected up to 16 changes');
  const seen = new Set();
  const previews = request.changes.map(item => {
    check(operations.includes(item?.op), 'Expected a change');
    const preview = change(store, scope, item, 'preview');
    check(!seen.has(preview.id), 'Only one change per record in a plan');
    seen.add(preview.id);
    return preview;
  });
  return { status: 'plan', previews };
}

// Host configuration is deliberately outside the JSON command.
function execute({ root, scope, access = 'preview' }, request) {
  check(['preview', 'write', 'approved'].includes(access), 'Invalid access');
  check(request && typeof request.op === 'string', 'Missing operation');
  if (request.op === 'skip') {
    fields(request, ['op']);
    return { status: 'skipped' };
  }
  const mutate = operations.includes(request.op);
  const result = withFolder(root, scope, mutate && access !== 'preview', store => {
    if (mutate) return change(store, scope, request, access);
    switch (request.op) {
      case 'plan': return plan(store, scope, request);
      case 'get': {
        fields(request, ['op', 'kind', 'key']);
        return { item: store.read(request.kind, request.key) };
      }
      case 'index': {
        fields(request, ['op', 'kind']);
        const kinds = request.kind === undefined ? store.kinds : [request.kind];
        return { ids: kinds.flatMap(kind => store.keys(kind).map(key => kind + '/' + key)) };
      }
      case 'brief': return brief(scope, store, request);
      case 'recall': return recall(store, request);
      case 'review':
        fields(request, ['op']);
        return review(store);
      default: throw new Error('Unknown operation');
    }
  });
  return { scope, ...result };
}

module.exports = { initialize, execute };
