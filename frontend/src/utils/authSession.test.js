import assert from 'node:assert/strict';
import test from 'node:test';

import {
  buildAuthRequestOptions,
  getInMemoryCsrfToken,
  setInMemoryCsrfToken,
  validateCredentialsInput,
} from './authSession.js';

test('CSRF token stays in memory and attaches only to mutating requests with credentials include', () => {
  setInMemoryCsrfToken('csrf-test-token-123');
  assert.equal(getInMemoryCsrfToken(), 'csrf-test-token-123');

  const getOpts = buildAuthRequestOptions({ method: 'GET' });
  assert.equal(getOpts.credentials, 'include');
  assert.equal('X-CSRF-Token' in getOpts.headers, false);

  const postOpts = buildAuthRequestOptions({ method: 'POST', body: '{}' });
  assert.equal(postOpts.credentials, 'include');
  assert.equal(postOpts.headers['X-CSRF-Token'], 'csrf-test-token-123');

  const putOpts = buildAuthRequestOptions({ method: 'PUT', body: '{}' });
  assert.equal(putOpts.headers['X-CSRF-Token'], 'csrf-test-token-123');

  setInMemoryCsrfToken('');
  assert.equal(getInMemoryCsrfToken(), '');
});

test('registration enforces >= 12 char password and normalized email validation', () => {
  assert.match(
    validateCredentialsInput({ mode: 'register', email: 'bad-email', password: 'longpassword123' }),
    /valid email/i
  );
  assert.match(
    validateCredentialsInput({ mode: 'register', email: 'user@example.com', password: 'short' }),
    /12 characters/i
  );
  assert.equal(
    validateCredentialsInput({ mode: 'register', email: 'user@example.com', password: 'StrongPassword123' }),
    null
  );
});
