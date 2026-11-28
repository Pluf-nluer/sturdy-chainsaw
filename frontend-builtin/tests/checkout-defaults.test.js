// Copyright (C) 2026 cxtra contributors.
// SPDX-License-Identifier: AGPL-3.0-only
import test from 'node:test';
import assert from 'node:assert/strict';
import { initializeCheckout, addressNames } from '../src/marketplace/checkoutDefaults.js';

test('checkout saves registered email then default addresses using each fresh revision', async () => {
  let current = {cart: {lines: [{}], updatedAt: '0'}, shippingRequired: true};
  const writes = [];
  const update = (kind, values) => {
    assert.equal(values.expectedUpdatedAt, current.cart.updatedAt);
    writes.push({kind, ...values});
    current = {...current, cart: {...current.cart, updatedAt: String(writes.length)},
      ...(kind === 'email' ? {email: values.email} : {[kind === 'BILLING' ? 'billingAddress' : 'shippingAddress']: {firstName: values.firstName}})};
  };
  const api = {
    setEmail: async values => update('email', values),
    setAddress: async values => update(values.kind, values),
    getCheckout: async () => ({checkout: current}),
  };
  const result = await initializeCheckout(current, [{id: 'wrong', recipient: 'Other'},
    {id: 'default', isDefault: true, recipient: 'Amber Collector'}], 'account@example.test', api);
  assert.equal(result.email, 'account@example.test');
  assert.equal(writes.length, 3);
  assert.deepEqual(writes.slice(1).map(w => w.addressId), ['default', 'default']);
  assert.deepEqual(writes.map(w => w.expectedUpdatedAt), ['0', '1', '2']);
  await initializeCheckout(current, [{id: 'default', isDefault: true}], 'new@example.test', api);
  assert.equal(writes.length, 3); // preserve existing contact/address on retry
});

test('digital checkout only sets billing, and no default is never guessed', async () => {
  const c = {cart: {lines: [{}], updatedAt: '0'}, email: 'chosen@example.test', shippingRequired: false};
  const calls = [];
  const api = {setEmail: () => assert.fail('must retain selected email'),
    setAddress: async values => calls.push(values), getCheckout: async () => ({checkout: c})};
  await initializeCheckout(c, [{id: 1, isDefault: true, recipient: 'Amber'}], 'account@example.test', api);
  assert.equal(calls.length, 1); assert.equal(calls[0].kind, 'BILLING');
  assert.equal(calls[0].lastName, '');
  calls.length = 0;
  await initializeCheckout(c, [{id: 2, recipient: 'Other'}], 'account@example.test', api);
  assert.equal(calls.length, 0);
  assert.deepEqual(addressNames({recipient: ' Amber  Jade Collector '}), {firstName: 'Amber', lastName: 'Jade Collector'});
});

test('a rejected default update stops initialization without further writes', async () => {
  const failure = Error('Checkout changed');
  const api = {setEmail: async () => {throw failure;}, setAddress: () => assert.fail('must stop')};
  await assert.rejects(initializeCheckout({cart: {lines: [{}]}}, [{isDefault:true}], 'account@example.test', api), failure);
});
