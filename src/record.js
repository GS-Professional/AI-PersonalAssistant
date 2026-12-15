'use strict';

const { createHash } = require('node:crypto');

const shared = ['preference', 'knowledge', 'workflow', 'session'];
const personal = ['profile', 'goal', ...shared];
const project = ['overview', 'context', 'decision', 'requirement', 'task', ...shared];
const origins = ['user', 'verified', 'proposal'];
const states = ['active', 'archived'];

function check(condition, message) {
  if (!condition) throw new Error(message);
}

function fields(object, names) {
  check(object !== null && typeof object === 'object' && !Array.isArray(object),
    'Expected a JSON object');
  check(Object.keys(object).every(name => names.includes(name)), 'Unexpected field');
}

function slug(value) {
  check(typeof value === 'string' && /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(value)
    && value.length <= 64 && !/^(?:con|prn|aux|nul|com\d|lpt\d)$/.test(value),
    'Use a lowercase slug of up to 64 characters');
  screen(value);
  return value;
}

function scopeInfo(scope) {
  if (scope === 'personal') return { parts: ['personal'], kinds: personal };
  check(typeof scope === 'string' && scope.startsWith('project:'), 'Specify a scope');
  return { parts: ['projects', slug(scope.slice(8))], kinds: project };
}

function identity(kinds, kind, key) {
  check(kinds.includes(kind), 'Invalid kind for this scope');
  slug(key);
  if (kind === 'overview' || kind === 'context') check(key === 'current', 'Use key current');
  return kind + '/' + key;
}

function clean(value, max, multiline = false) {
  check(typeof value === 'string' && value.trim() && value.length <= max, 'Invalid text length');
  check(!/[\x00-\x08\x0b-\x1f\x7f\uFFFD]|\p{Cs}/u.test(value), 'Invalid character');
  if (!multiline) check(!/[\n\t]/.test(value), 'Expected a single line');
  return value.trim();
}

// A secondary safeguard only. The host must filter sensitive input before submission.
function screen(value) {
  const pattern = /-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:\bsk-|gh[pousr]_|github_pat_)[\w-]{12,}|AKIA[A-Z0-9]{16}|(?:password|passwd|api[_ -]?key|token|secret)\s*[:=]\s*\S+|bearer\s+\S{8,}/i;
  check(!pattern.test(value), 'Possible credential. Omit it entirely.');
}

function validateContent(input) {
  const title = clean(input.title, 120);
  const body = clean(input.body, 4000, true);
  const source = clean(input.source, 160);
  check(origins.includes(input.origin), 'Invalid origin');
  screen([title, body, source].join('\n'));
  return { title, body, origin: input.origin, source };
}

// The timestamp describes a write, not the time at which an event occurred.
function encode(row) {
  return [
    '# ' + row.title, '',
    '- Format: memory-v1',
    '- State: ' + row.state,
    '- Origin: ' + row.origin,
    '- Source: ' + row.source,
    '- Updated: ' + row.updated,
    '', row.body, ''
  ].join('\n');
}

function decode(text) {
  const lines = text.replace(/\r\n/g, '\n').split('\n');
  function after(i, prefix) {
    check(lines[i]?.startsWith(prefix), 'Invalid record header');
    return lines[i].slice(prefix.length);
  }
  check(lines[1] === '' && lines[2] === '- Format: memory-v1' && lines[7] === '',
    'Invalid memory format');
  const state = after(3, '- State: ');
  const updated = after(6, '- Updated: ');
  check(states.includes(state) && Number.isFinite(Date.parse(updated))
    && new Date(updated).toISOString() === updated, 'Invalid state or timestamp');
  const content = validateContent({
    title: after(0, '# '), origin: after(4, '- Origin: '),
    source: after(5, '- Source: '), body: lines.slice(8).join('\n')
  });
  return { ...content, state, updated };
}

function revision(scope, id, text) {
  return createHash('sha256').update(JSON.stringify([scope, id, text])).digest('hex');
}

module.exports = {
  check, fields, scopeInfo, identity, clean, validateContent, encode, decode, revision
};
