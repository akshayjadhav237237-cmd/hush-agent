// Vercel serverless function: POST /api/waitlist
//
// Takes { email, use?, website? } from the early-access form on the home page and forwards it to the webhook in the
// WAITLIST_WEBHOOK_URL environment variable (a Slack incoming webhook, a Zapier or Make hook, a Google Apps Script web app, ...).
//
//   - Nothing is stored here, and the address is never written to the logs.
//   - Without WAITLIST_WEBHOOK_URL it answers 503, and the page falls back to a public GitHub issue.
//   - "website" is a hidden field that people never fill in. If it has a value, the sender is a bot, and we pretend it worked.
//
// See docs/LAUNCH_CHECKLIST.md for how to set the webhook.

const MAX_BODY_CHARS = 4000;
const MAX_USE_CHARS = 500;
const EMAIL_RE = /^[^\s@<>()[\]\\,;:"]+@[^\s@<>()[\]\\,;:"]+\.[^\s@<>()[\]\\,;:"]{2,}$/;

function reply(res, status, body) {
  res.setHeader('Cache-Control', 'no-store');
  res.status(status).json(body);
}

/** Browsers send Origin on cross-site POSTs. Refuse any that is not this site. */
function sameOrigin(req) {
  const headers = req.headers || {};
  const origin = headers.origin;
  if (!origin) return true;
  if (!headers.host) return false;
  try {
    return new URL(origin).host === headers.host;
  } catch {
    return false;
  }
}

export default async function handler(req, res) {
  if (req.method !== 'POST') {
    res.setHeader('Allow', 'POST');
    return reply(res, 405, { ok: false, error: 'method_not_allowed' });
  }
  if (!sameOrigin(req)) return reply(res, 403, { ok: false, error: 'forbidden' });

  const headers = req.headers || {};
  const contentType = String(headers['content-type'] || '').toLowerCase();
  if (!contentType.startsWith('application/json')) return reply(res, 415, { ok: false, error: 'json_required' });

  const rawLength = headers['content-length'];
  if (rawLength !== undefined) {
    const contentLength = Number(rawLength);
    if (!Number.isFinite(contentLength) || contentLength < 0) return reply(res, 400, { ok: false, error: 'bad_request' });
    if (contentLength > MAX_BODY_CHARS) return reply(res, 413, { ok: false, error: 'payload_too_large' });
  }

  const body = req.body && typeof req.body === 'object' && !Array.isArray(req.body) ? req.body : null;
  if (!body) return reply(res, 400, { ok: false, error: 'bad_request' });

  let serialized;
  try {
    serialized = JSON.stringify(body);
  } catch {
    return reply(res, 400, { ok: false, error: 'bad_request' });
  }
  if (serialized.length > MAX_BODY_CHARS) return reply(res, 413, { ok: false, error: 'payload_too_large' });

  if (typeof body.website === 'string' && body.website.trim() !== '') return reply(res, 200, { ok: true });

  const email = typeof body.email === 'string' ? body.email.trim() : '';
  const use = typeof body.use === 'string' ? body.use.trim().slice(0, MAX_USE_CHARS) : '';
  if (!email || email.length > 254 || !EMAIL_RE.test(email)) return reply(res, 422, { ok: false, error: 'invalid_email' });

  let hook;
  try {
    hook = new URL(process.env.WAITLIST_WEBHOOK_URL || '');
  } catch {
    return reply(res, 503, { ok: false, error: 'not_configured' });
  }
  if (hook.protocol !== 'https:') return reply(res, 503, { ok: false, error: 'not_configured' });

  // Slack treats <...> and & in "text" as markup, so a visitor could ping a whole channel. Keep the text plain.
  const plainUse = use.replace(/[<>&]/g, ' ');
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const upstream = await fetch(hook, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        text: `New Hush early-access request: ${email}${plainUse ? ` | ${plainUse}` : ''}`,
        email,
        use,
        source: 'hush-landing',
        at: new Date().toISOString(),
      }),
      signal: controller.signal,
    });
    if (!upstream.ok) return reply(res, 502, { ok: false, error: 'upstream_failed' });
    return reply(res, 200, { ok: true });
  } catch {
    return reply(res, 502, { ok: false, error: 'upstream_failed' });
  } finally {
    clearTimeout(timer);
  }
}
