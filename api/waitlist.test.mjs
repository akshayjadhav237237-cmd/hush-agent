// Tests for api/waitlist.js (Vercel serverless waitlist endpoint). Run with: npm run test:site
import assert from 'node:assert/strict';
import { afterEach, test } from 'node:test';
import handler from './waitlist.js';

const WEBHOOK_SECRET = 'https://webhook.example.invalid/hook/fake-secret-token';
const ORIG_ENV = process.env.WAITLIST_WEBHOOK_URL;
const ORIG_FETCH = globalThis.fetch;

function makeReq({
  method = 'POST',
  headers = {},
  body = { email: 'alice@example.com' },
} = {}) {
  return {
    method,
    headers: {
      host: 'hush.example.com',
      origin: 'https://hush.example.com',
      'content-type': 'application/json',
      ...headers,
    },
    body,
  };
}

function makeRes() {
  const headers = {};
  return {
    statusCode: null,
    headers,
    body: null,
    setHeader(name, value) {
      headers[String(name).toLowerCase()] = value;
    },
    status(code) {
      this.statusCode = code;
      return this;
    },
    json(payload) {
      this.body = payload;
      return this;
    },
  };
}

function assertNoLeak(res) {
  assert.equal(res.headers['cache-control'], 'no-store');
  const serialized = JSON.stringify({ headers: res.headers, body: res.body });
  for (const sensitive of [WEBHOOK_SECRET, 'webhook.example.invalid', 'fake-secret-token']) {
    assert.ok(!serialized.includes(sensitive), `Response leaked sensitive token: ${sensitive}`);
  }
}

afterEach(() => {
  if (ORIG_ENV === undefined) delete process.env.WAITLIST_WEBHOOK_URL;
  else process.env.WAITLIST_WEBHOOK_URL = ORIG_ENV;
  globalThis.fetch = ORIG_FETCH;
});

test('valid email submission forwards sanitized payload to webhook and returns 200', async () => {
  process.env.WAITLIST_WEBHOOK_URL = WEBHOOK_SECRET;
  const calls = [];
  globalThis.fetch = async (url, init) => {
    calls.push({ url: String(url), init });
    return { ok: true, status: 200 };
  };

  const longUse = `<team> & ${'x'.repeat(600)}`;
  const req = makeReq({
    body: {
      email: '  alice@example.com  ',
      use: `  ${longUse}  `,
      website: '   ',
    },
  });
  const res = makeRes();
  await handler(req, res);

  assert.equal(res.statusCode, 200);
  assert.deepEqual(res.body, { ok: true });
  assertNoLeak(res);
  assert.ok(!JSON.stringify(res.body).includes('alice@example.com'));

  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, WEBHOOK_SECRET);
  assert.equal(calls[0].init.method, 'POST');
  const sent = JSON.parse(calls[0].init.body);
  assert.equal(sent.email, 'alice@example.com');
  assert.equal(sent.use.length, 500);
  assert.equal(sent.source, 'hush-landing');
  assert.ok(!sent.text.includes('<') && !sent.text.includes('>') && !sent.text.includes('&'));
  assert.ok(!Number.isNaN(Date.parse(sent.at)));

  // Omitted Origin header (e.g. non-browser client) is also accepted.
  const noOriginReq = makeReq();
  delete noOriginReq.headers.origin;
  const noOriginRes = makeRes();
  await handler(noOriginReq, noOriginRes);
  assert.equal(noOriginRes.statusCode, 200);
  assert.equal(calls.length, 2);
});

test('rejects non-POST, cross-origin, missing host with origin, and non-JSON requests', async () => {
  process.env.WAITLIST_WEBHOOK_URL = WEBHOOK_SECRET;
  let fetchCalled = false;
  globalThis.fetch = async () => {
    fetchCalled = true;
    return { ok: true };
  };

  const getRes = makeRes();
  await handler(makeReq({ method: 'GET' }), getRes);
  assert.equal(getRes.statusCode, 405);
  assert.equal(getRes.headers.allow, 'POST');
  assert.deepEqual(getRes.body, { ok: false, error: 'method_not_allowed' });
  assertNoLeak(getRes);

  const originRes = makeRes();
  await handler(makeReq({ headers: { origin: 'https://evil.example' } }), originRes);
  assert.equal(originRes.statusCode, 403);
  assert.deepEqual(originRes.body, { ok: false, error: 'forbidden' });
  assertNoLeak(originRes);

  const noHostReq = makeReq();
  delete noHostReq.headers.host;
  const noHostRes = makeRes();
  await handler(noHostReq, noHostRes);
  assert.equal(noHostRes.statusCode, 403);
  assert.deepEqual(noHostRes.body, { ok: false, error: 'forbidden' });
  assertNoLeak(noHostRes);

  const typeRes = makeRes();
  await handler(makeReq({ headers: { 'content-type': 'text/plain' } }), typeRes);
  assert.equal(typeRes.statusCode, 415);
  assert.deepEqual(typeRes.body, { ok: false, error: 'json_required' });
  assertNoLeak(typeRes);

  assert.equal(fetchCalled, false);
});

test('invalid payload returns 400 and invalid email returns 422', async () => {
  process.env.WAITLIST_WEBHOOK_URL = WEBHOOK_SECRET;
  let fetchCalled = false;
  globalThis.fetch = async () => {
    fetchCalled = true;
    return { ok: true };
  };

  for (const badBody of [null, 'raw-string', ['a@b.com']]) {
    const res = makeRes();
    await handler(makeReq({ body: badBody }), res);
    assert.equal(res.statusCode, 400);
    assert.deepEqual(res.body, { ok: false, error: 'bad_request' });
    assertNoLeak(res);
  }

  for (const badHeader of ['lots', '-1']) {
    const res = makeRes();
    await handler(makeReq({ headers: { 'content-length': badHeader } }), res);
    assert.equal(res.statusCode, 400);
    assert.deepEqual(res.body, { ok: false, error: 'bad_request' });
    assertNoLeak(res);
  }

  for (const badEmail of ['', 'not-an-email', 'a@b', 'a@b.c', `${'a'.repeat(250)}@example.com`, 'bad <user>@example.com']) {
    const res = makeRes();
    await handler(makeReq({ body: { email: badEmail } }), res);
    assert.equal(res.statusCode, 422);
    assert.deepEqual(res.body, { ok: false, error: 'invalid_email' });
    assertNoLeak(res);
  }

  assert.equal(fetchCalled, false);
});

test('honeypot field returns 200 silently without forwarding to webhook', async () => {
  process.env.WAITLIST_WEBHOOK_URL = WEBHOOK_SECRET;
  let fetchCalled = false;
  globalThis.fetch = async () => {
    fetchCalled = true;
    return { ok: true };
  };

  const res = makeRes();
  await handler(makeReq({ body: { email: 'not-even-valid', website: 'https://spam.example' } }), res);
  assert.equal(res.statusCode, 200);
  assert.deepEqual(res.body, { ok: true });
  assert.equal(fetchCalled, false);
  assertNoLeak(res);
});

test('enforces request size limit with 413 for oversized body or content-length', async () => {
  process.env.WAITLIST_WEBHOOK_URL = WEBHOOK_SECRET;
  let fetchCalled = false;
  globalThis.fetch = async () => {
    fetchCalled = true;
    return { ok: true };
  };

  const bigBodyRes = makeRes();
  await handler(makeReq({ body: { email: 'alice@example.com', use: 'a'.repeat(4001) } }), bigBodyRes);
  assert.equal(bigBodyRes.statusCode, 413);
  assert.deepEqual(bigBodyRes.body, { ok: false, error: 'payload_too_large' });
  assertNoLeak(bigBodyRes);

  const bigHeaderRes = makeRes();
  await handler(makeReq({ headers: { 'content-length': '4001' } }), bigHeaderRes);
  assert.equal(bigHeaderRes.statusCode, 413);
  assert.deepEqual(bigHeaderRes.body, { ok: false, error: 'payload_too_large' });
  assertNoLeak(bigHeaderRes);

  assert.equal(fetchCalled, false);
});

test('missing or insecure WAITLIST_WEBHOOK_URL returns 503 fallback without calling fetch', async () => {
  let fetchCalled = false;
  globalThis.fetch = async () => {
    fetchCalled = true;
    return { ok: true };
  };

  for (const val of [undefined, '', 'not-a-url', 'http://insecure.example/hook']) {
    if (val === undefined) delete process.env.WAITLIST_WEBHOOK_URL;
    else process.env.WAITLIST_WEBHOOK_URL = val;

    const res = makeRes();
    await handler(makeReq(), res);
    assert.equal(res.statusCode, 503);
    assert.deepEqual(res.body, { ok: false, error: 'not_configured' });
    assertNoLeak(res);
  }

  assert.equal(fetchCalled, false);
});

test('webhook non-ok response and network failure return 502 without crashing or leaking secrets', async () => {
  process.env.WAITLIST_WEBHOOK_URL = WEBHOOK_SECRET;

  globalThis.fetch = async () => ({
    ok: false,
    status: 500,
    text: async () => `Upstream error for ${WEBHOOK_SECRET}`,
  });
  const failRes = makeRes();
  await handler(makeReq(), failRes);
  assert.equal(failRes.statusCode, 502);
  assert.deepEqual(failRes.body, { ok: false, error: 'upstream_failed' });
  assertNoLeak(failRes);

  globalThis.fetch = async () => {
    throw new Error(`connect ECONNREFUSED ${WEBHOOK_SECRET}`);
  };
  const errRes = makeRes();
  await handler(makeReq(), errRes);
  assert.equal(errRes.statusCode, 502);
  assert.deepEqual(errRes.body, { ok: false, error: 'upstream_failed' });
  assertNoLeak(errRes);
});
