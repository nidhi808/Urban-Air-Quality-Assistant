import test from 'node:test';
import assert from 'node:assert/strict';
import { isKnownRoute, normalizeRoutePath, resolveTabFromPath } from './routing.js';

test('root and known tab routes resolve cleanly', () => {
  assert.equal(normalizeRoutePath('/'), '/');
  assert.equal(normalizeRoutePath('/indoor/'), '/indoor');
  assert.equal(isKnownRoute('/'), true);
  assert.equal(isKnownRoute('/index.html'), true);
  assert.equal(isKnownRoute('/routine'), true);
  assert.equal(resolveTabFromPath('/'), 'dashboard');
  assert.equal(resolveTabFromPath('/community/'), 'community');
});

test('unknown paths trigger 404 route check', () => {
  assert.equal(isKnownRoute('/does-not-exist'), false);
  assert.equal(isKnownRoute('/admin/secret'), false);
  assert.equal(resolveTabFromPath('/does-not-exist'), null);
});
