// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import { test, afterEach } from 'node:test';
import assert from 'node:assert/strict';
import { graphql, ApiFailure } from '../src/api/client.js';
const original = globalThis.fetch;
afterEach(() => { globalThis.fetch = original; });
test('uses session cookies and CSRF, with no native app token or retry', async () => {
  const calls = [];
  globalThis.fetch = async (...args) => {
    calls.push(args);
    return calls.length === 1 ? { ok: true, json: async () => ({ csrfToken: 'test-token' }) }
      : { ok: true, headers: new Headers({ 'X-Request-ID': 'request-1' }), json: async () => ({ data: { me: null } }) };
  };
  assert.equal((await graphql('query { me { id } }')).requestId, 'request-1');
  assert.equal(calls.length, 2); assert.equal(calls[1][1].headers['X-CSRFToken'], 'test-token');
  assert.equal(calls[1][1].credentials, 'same-origin'); assert.equal(calls[1][1].headers.Authorization, undefined);
});
test('lost mutation response never triggers an automatic retry', async () => {
  let count = 0;
  globalThis.fetch = async () => {
    count++;
    if (count === 1) return { ok: true, json: async () => ({ csrfToken: 'token' }) };
    throw new TypeError('Network unavailable');
  };
  await assert.rejects(graphql('mutation { logout { ok } }'), /may have completed/);
  assert.equal(count, 2);
});
test('CSRF failure preserves structured error for the UI', async () => {
  let count = 0;
  globalThis.fetch = async () => ++count === 1 ? { ok: true, json: async () => ({ csrfToken: 'token' }) }
    : { ok: false, status: 403, headers: new Headers(), json: async () => ({ error: { code: 'CSRF_FAILED', message: 'Refresh CSRF.' } }) };
  await assert.rejects(graphql('query { serviceVersion }'), e => e instanceof ApiFailure && e.body.error.code === 'CSRF_FAILED');
});
