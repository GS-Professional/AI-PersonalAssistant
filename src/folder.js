'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { check, scopeInfo, identity, decode, revision } = require('./record');

const marker = '.memory-v1';
const signature = 'AI-PersonalAssistant markdown vault v1\n';
const directoryOptions = { mode: 0o700 };
const fileOptions = { mode: 0o600, flag: 'wx' };

function stat(file) {
  return fs.lstatSync(file, { throwIfNoEntry: false });
}

function outsideCheckout(directory) {
  check(path.isAbsolute(directory), 'Vault path must be absolute');
  for (let p = directory; ; p = path.dirname(p)) {
    check(!stat(path.join(p, '.git')) && !stat(path.join(p, 'package.json')),
      'Keep memory outside Git and package directories');
    if (path.dirname(p) === p) break;
  }
}

// An explicit host operation, never available as a model request.
function initialize(root) {
  check(path.isAbsolute(root), 'Vault path must be absolute');
  const parent = fs.realpathSync(path.dirname(root));
  outsideCheckout(parent);
  const target = path.join(parent, path.basename(root));
  fs.mkdirSync(target, directoryOptions); // refuse any existing path
  fs.writeFileSync(path.join(target, marker), signature, fileOptions);
}

function readFile(file) {
  const info = stat(file);
  if (!info) return null;
  check(info.isFile() && info.nlink === 1 && info.size <= 32768,
    'Expected a small regular file without links');
  const bytes = fs.readFileSync(file);
  const text = bytes.toString('utf8');
  check(!text.includes('\uFFFD'), 'Expected readable UTF-8');
  return text;
}

function verifiedRoot(root) {
  check(path.isAbsolute(root) && stat(root)?.isDirectory(), 'Invalid vault root');
  const base = fs.realpathSync(root);
  outsideCheckout(base);
  check(readFile(path.join(base, marker)) === signature, 'Unrecognized vault');
  return base;
}

function folder(base, scope) {
  const { parts, kinds } = scopeInfo(scope);

  function category(kind, create = false) {
    check(kinds.includes(kind), 'Invalid category');
    let dir = base;
    for (const segment of [...parts, kind]) {
      dir = path.join(dir, segment);
      if (!stat(dir)) {
        if (!create) return null;
        fs.mkdirSync(dir, directoryOptions);
      }
      check(stat(dir).isDirectory(), 'Unexpected file or linked directory');
    }
    return dir;
  }

  function keys(kind) {
    const dir = category(kind);
    if (!dir) return [];
    return fs.readdirSync(dir).filter(name => name.endsWith('.md')).map(name => {
      const key = name.slice(0, -3);
      identity(kinds, kind, key);
      return key;
    }).sort();
  }

  function read(kind, key) {
    const id = identity(kinds, kind, key);
    const dir = category(kind);
    if (!dir) return null;
    const text = readFile(path.join(dir, key + '.md'));
    if (text === null) return null;
    try {
      return { id, kind, key, ...decode(text), revision: revision(scope, id, text) };
    } catch (error) {
      throw new Error(id + ' — ' + error.message);
    }
  }

  function write(kind, key, text) {
    identity(kinds, kind, key);
    const dir = category(kind, true);
    const file = path.join(dir, key + '.md');
    if (text === null) {
      fs.unlinkSync(file);
      return;
    }
    const temp = path.join(dir, '.memory-tmp-' + randomUUID());
    const fd = fs.openSync(temp, 'wx', 0o600);
    try {
      try {
        fs.writeFileSync(fd, text);
        fs.fsyncSync(fd);
      } finally {
        fs.closeSync(fd);
      }
      fs.renameSync(temp, file);
    } finally {
      if (stat(temp)) fs.unlinkSync(temp);
    }
  }

  return { kinds, keys, read, write };
}

// Cooperating clients serialize mutations. A crashed writer leaves a visible lock.
function withFolder(root, scope, mutate, run) {
  const base = verifiedRoot(root);
  const store = folder(base, scope);
  if (!mutate) return run(store);
  const lock = path.join(base, '.memory-lock');
  try {
    fs.mkdirSync(lock, directoryOptions);
  } catch (error) {
    if (error.code === 'EEXIST') throw new Error('Vault busy. Check for an active writer.');
    throw error;
  }
  try {
    return run(store);
  } finally {
    fs.rmdirSync(lock);
  }
}

module.exports = { initialize, withFolder };
