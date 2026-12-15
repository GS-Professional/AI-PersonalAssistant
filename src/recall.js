'use strict';

const { check, clean, fields } = require('./record');

const resumeOrder = ['context', 'overview', 'requirement', 'decision', 'task', 'preference'];
const words = text => new Set(text.normalize('NFKC').toLowerCase().match(/[\p{L}\p{M}\p{N}]+/gu) || []);

function rank(row, terms) {
  const title = words(row.id + ' ' + row.title);
  const body = words(row.body);
  let score = 0;
  for (const term of terms) {
    if (title.has(term)) score += 3;
    else if (body.has(term)) score++;
  }
  return score;
}

function historical(row) {
  return row.state === 'archived' || row.kind === 'session';
}

function recall(store, request) {
  fields(request, ['op', 'mode', 'query', 'budget', 'limit', 'kind']);
  const { mode, kind, budget = 6000, limit = 8 } = request;
  check(['resume', 'search', 'history'].includes(mode), 'Invalid recall mode');
  check(Number.isInteger(budget) && budget >= 128 && budget <= 32000, 'Invalid budget');
  check(Number.isInteger(limit) && limit >= 1 && limit <= 50, 'Invalid limit');
  if (kind !== undefined) check(store.kinds.includes(kind), 'Invalid kind');
  const terms = request.query === undefined ? new Set() : words(clean(request.query, 500));
  check(mode !== 'search' || terms.size > 0, 'Search needs keywords');
  check(mode !== 'resume' || (kind === undefined && request.query === undefined),
    'Use search for targeted recall');

  const candidates = [];
  for (const category of store.kinds) {
    if (kind && kind !== category) continue;
    if (mode === 'resume' && !resumeOrder.includes(category)) continue;
    if (mode === 'search' && category === 'session') continue;
    for (const key of store.keys(category)) {
      const row = store.read(category, key);
      if (!row) continue; // A concurrent forget can remove a listed record.
      if (historical(row) !== (mode === 'history') || row.origin === 'proposal') continue;
      const priority = mode === 'resume' ? -resumeOrder.indexOf(category) : rank(row, terms);
      if (terms.size && !priority) continue;
      candidates.push({ row, priority });
    }
  }
  candidates.sort((a, b) => b.priority - a.priority ||
    b.row.updated.localeCompare(a.row.updated) || a.row.id.localeCompare(b.row.id, 'en'));
  const items = [];
  let used = 2; // JSON array brackets
  for (const { row } of candidates) {
    const cost = JSON.stringify(row).length + (items.length ? 1 : 0);
    if (cost + used > budget) continue;
    items.push(row);
    used += cost;
    if (items.length === limit) break;
  }
  return { items, used, omitted: candidates.length - items.length };
}

// Suggestions only. Never merge two independently sourced claims automatically.
function review(store) {
  const duplicates = new Map();
  const proposals = [];
  const archived = [];
  for (const kind of store.kinds) {
    for (const key of store.keys(kind)) {
      const row = store.read(kind, key);
      if (!row) continue;
      if (row.state === 'archived') archived.push(row.id);
      else if (row.origin === 'proposal') proposals.push(row.id);
      else if (!historical(row)) {
        const normalized = row.body.normalize('NFKC').trim().replace(/\s+/g, ' ').toLowerCase();
        if (!duplicates.has(normalized)) duplicates.set(normalized, []);
        duplicates.get(normalized).push(row.id);
      }
    }
  }
  return { proposals, archived, similar: [...duplicates.values()].filter(ids => ids.length > 1) };
}

module.exports = { recall, review };
