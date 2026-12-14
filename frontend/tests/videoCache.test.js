import test from 'node:test';
import assert from 'node:assert/strict';
import { cachedVideoId, rememberVideoId } from '../src/api/videoCache.js';

test('keep concurrent matches, drop expired or unverified IDs', () => {
  let raw = JSON.stringify({1: 'legacy', 2: { id: 'old', at: Date.now() - 7*86400000 }});
  globalThis.localStorage = { getItem: () => raw, setItem: (_, v) => { raw = v; } };
  rememberVideoId(3, 'recent');
  rememberVideoId(4, 'next');
  assert.equal(cachedVideoId(3), 'recent');
  assert.equal(cachedVideoId(4), 'next');
  assert.deepEqual(Object.keys(JSON.parse(raw)), ['3', '4']);
  delete globalThis.localStorage;
});

test('blocked storage does not interrupt playback', () => {
  assert.equal(cachedVideoId(3), null);
  assert.doesNotThrow(() => rememberVideoId(3, 'valid'));
});
