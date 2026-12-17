#!/usr/bin/env node
/**
 * JobPilot mock ATS server.
 *
 * Serves the local fixtures in ./mock-ats on 127.0.0.1:8792 (PORT override) and
 * records submitted forms in memory so tests can assert on them.
 *
 * Node built-ins only. No external assets or network calls are made by these
 * fixtures (network_fail.html intentionally navigates to a dead local port).
 *
 * Endpoints
 *   GET  /                    fixture index
 *   GET  /<name>.html         static fixture page
 *   POST /submit/<kind>       record an application attempt, 303 to a result page
 *   GET  /thank-you           success page with ?ref=APP-2026-0001
 *   GET  /already-applied     duplicate-application page with ?ref=APP-2025-0999
 *   GET  /submissions         JSON list of recorded attempts
 *   POST /reset (GET /reset)  clear recorded attempts + submitted state
 *   GET  /health, /__alive    liveness JSON
 */

import http from 'node:http';
import fsSync from 'node:fs';
import fsp from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const MOCK_DIR = path.join(__dirname, 'mock-ats');

const DEFAULT_PORT = 8792;
const DEFAULT_HOST = '127.0.0.1';

/** Fixed references keep the tests deterministic. */
export const SUBMISSION_REFS = Object.freeze({
  single: 'APP-2026-0001',
  multi: 'APP-2026-0042',
  dynamic: 'APP-2026-0077',
  duplicate: 'APP-2025-0999',
  captcha: 'APP-2026-0100',
  login: 'APP-2026-0101',
  validation: 'APP-2026-0102',
  ats: 'APP-2026-0103',
  js: 'APP-2026-0104',
  network: 'APP-2026-0105',
});

const CONTENT_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.txt': 'text/plain; charset=utf-8',
  '.png': 'image/png',
};

function sendJson(res, status, payload) {
  const body = JSON.stringify(payload, null, 2);
  res.writeHead(status, {
    'Content-Type': 'application/json; charset=utf-8',
    'Content-Length': Buffer.byteLength(body),
    'Cache-Control': 'no-store',
  });
  res.end(body);
}

function sendHtml(res, status, html, extraHeaders = {}) {
  const body = Buffer.from(html, 'utf8');
  res.writeHead(status, {
    'Content-Type': 'text/html; charset=utf-8',
    'Content-Length': body.length,
    'Cache-Control': 'no-store',
    ...extraHeaders,
  });
  res.end(body);
}

function redirect(res, location) {
  res.writeHead(303, { Location: location, 'Cache-Control': 'no-store' });
  res.end();
}

function freshCookieHeader() {
  const value = crypto.randomBytes(8).toString('hex');
  return `mock_ats_visit=${value}; Path=/; SameSite=Lax`;
}

function escapeHtml(value) {
  return String(value == null ? '' : value)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

function readRawBody(req, limit = 2 * 1024 * 1024) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    let size = 0;
    req.on('data', (chunk) => {
      size += chunk.length;
      if (size > limit) {
        reject(new Error('request body too large'));
        req.destroy();
        return;
      }
      chunks.push(chunk);
    });
    req.on('end', () => resolve(Buffer.concat(chunks)));
    req.on('error', reject);
  });
}

function parseUrlEncoded(text) {
  const fields = {};
  const params = new URLSearchParams(text);
  for (const [key, value] of params.entries()) fields[key] = value;
  return fields;
}

/**
 * Minimal multipart/form-data parser (text fields + filename metadata).
 * We never need the binary payload for assertions, only field names/values and
 * the uploaded filename.
 */
export function parseMultipart(buffer, contentType) {
  const match = /boundary=(?:"([^"]+)"|([^;]+))/i.exec(contentType || '');
  if (!match) return {};
  const boundary = `--${(match[1] || match[2] || '').trim()}`;
  if (!boundary || boundary === '--') return {};
  const raw = buffer.toString('latin1');
  const fields = {};
  for (let part of raw.split(boundary)) {
    if (!part) continue;
    part = part.replace(/^\r\n/, '');
    if (!part || part.startsWith('--')) continue;
    const sep = part.indexOf('\r\n\r\n');
    if (sep < 0) continue;
    const headerBlock = part.slice(0, sep);
    let content = part.slice(sep + 4);
    if (content.endsWith('\r\n')) content = content.slice(0, -2);
    const nameMatch = /name="([^"]*)"/i.exec(headerBlock);
    if (!nameMatch) continue;
    const name = nameMatch[1];
    const fileMatch = /filename="([^"]*)"/i.exec(headerBlock);
    if (fileMatch) {
      fields[name] = {
        filename: fileMatch[1],
        size: content.length,
        uploaded: true,
      };
    } else {
      fields[name] = Buffer.from(content, 'latin1').toString('utf8');
    }
  }
  return fields;
}

async function parseSubmittedFields(req) {
  const raw = await readRawBody(req);
  const contentType = String(req.headers['content-type'] || '');
  if (!raw.length) return {};
  if (/multipart\/form-data/i.test(contentType)) return parseMultipart(raw, contentType);
  if (/application\/json/i.test(contentType)) {
    try {
      const parsed = JSON.parse(raw.toString('utf8'));
      return parsed && typeof parsed === 'object' ? parsed : {};
    } catch {
      return {};
    }
  }
  return parseUrlEncoded(raw.toString('utf8'));
}

function thankYouHtml(ref) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Thank you for applying - Acme Analytics</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, sans-serif; max-width: 720px; margin: 60px auto; padding: 0 16px; color: #1f2933; line-height: 1.6; }
  h1 { font-size: 26px; }
  .card { border: 1px solid #cbd2d9; border-radius: 8px; padding: 20px 24px; background: #f8fafc; }
  .reference { font-weight: 700; color: #1a4fd6; }
</style>
</head>
<body>
<h1>Thank you for applying!</h1>
<div class="card">
  <p>Your application reference is <span class="reference">${escapeHtml(ref)}</span>.</p>
  <p>We have received your application. A recruiter will review it shortly.</p>
</div>
<p><a href="/">Back to the mock fixtures</a></p>
</body>
</html>`;
}

function alreadyAppliedHtml(ref) {
  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Already applied - Acme Analytics</title>
<style>
  body { font-family: system-ui, -apple-system, Segoe UI, sans-serif; max-width: 720px; margin: 60px auto; padding: 0 16px; color: #1f2933; line-height: 1.6; }
  h1 { font-size: 26px; }
  .card { border: 1px solid #f0b429; border-radius: 8px; padding: 20px 24px; background: #fffbeb; }
  .reference { font-weight: 700; color: #92400e; }
</style>
</head>
<body>
<h1>You have already applied to this position</h1>
<div class="card">
  <p>We found an existing application on file for this email address.</p>
  <p>Existing application reference: <span class="reference">${escapeHtml(ref)}</span>.</p>
</div>
<p><a href="/">Back to the mock fixtures</a></p>
</body>
</html>`;
}

function indexFallbackHtml(reason) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Mock ATS</title></head>
<body><h1>JobPilot Mock ATS</h1><p>${escapeHtml(reason || '')}</p></body></html>`;
}

function safeResolveStatic(pathname) {
  const decoded = decodeURIComponent(pathname);
  const candidate = path.resolve(MOCK_DIR, `.${decoded}`);
  const prefix = MOCK_DIR.endsWith(path.sep) ? MOCK_DIR : MOCK_DIR + path.sep;
  if (!candidate.startsWith(prefix) && candidate !== MOCK_DIR) return null;
  return candidate;
}

/**
 * Start the mock ATS server.
 * @param {{port?: number, host?: string, quiet?: boolean}} [options]
 * @returns {Promise<{server: http.Server, port: number, host: string, url: string, state: object, close: () => Promise<void>}>}
 */
export function startMockServer(options = {}) {
  const port = Number(options.port ?? process.env.PORT ?? DEFAULT_PORT);
  const host = options.host || DEFAULT_HOST;
  const quiet = options.quiet === true;

  const state = {
    submissions: [],
    submittedState: new Map(), // kind -> number of submissions
    nextId: 1,
    startedAt: new Date().toISOString(),
    resetAt: null,
  };

  const log = (...args) => {
    if (!quiet) console.log('[mock-ats]', ...args);
  };

  function resetState() {
    const cleared = state.submissions.length;
    state.submissions = [];
    state.submittedState.clear();
    state.nextId = 1;
    state.resetAt = new Date().toISOString();
    return cleared;
  }

  async function handle(req, res) {
    const parsed = new URL(req.url || '/', `http://${host}:${port}`);
    const pathname = parsed.pathname;
    const method = (req.method || 'GET').toUpperCase();

    if (pathname === '/__alive' || pathname === '/health') {
      return sendJson(res, 200, {
        healthy: true,
        service: 'jobpilot-mock-ats',
        port,
        submissions: state.submissions.length,
        reset_at: state.resetAt,
        started_at: state.startedAt,
      });
    }

    if (pathname === '/submissions') {
      return sendJson(res, 200, {
        count: state.submissions.length,
        submissions: state.submissions,
        refs: SUBMISSION_REFS,
      });
    }

    if (pathname === '/reset') {
      if (method !== 'POST' && method !== 'GET') {
        return sendJson(res, 405, { error: 'method_not_allowed' });
      }
      const cleared = resetState();
      return sendJson(res, 200, { ok: true, cleared, submissions: state.submissions.length });
    }

    if (method === 'POST' && pathname.startsWith('/submit/')) {
      const kind = pathname.slice('/submit/'.length).replace(/\/+$/, '').toLowerCase() || 'unknown';
      let fields = {};
      try {
        fields = await parseSubmittedFields(req);
      } catch (err) {
        return sendJson(res, 400, { error: `invalid_form_body: ${err.message}` });
      }
      const record = {
        id: state.nextId++,
        kind,
        at: new Date().toISOString(),
        fields,
        user_agent: String(req.headers['user-agent'] || ''),
        remote: String(req.socket.remoteAddress || ''),
        content_type: String(req.headers['content-type'] || ''),
      };
      state.submissions.push(record);
      state.submittedState.set(kind, (state.submittedState.get(kind) || 0) + 1);
      log(`recorded submission #${record.id} kind=${kind}`);
      const ref = SUBMISSION_REFS[kind] || 'APP-2026-0999';
      if (kind === 'duplicate') {
        return redirect(res, `/already-applied?ref=${encodeURIComponent(ref)}`);
      }
      return redirect(res, `/thank-you?ref=${encodeURIComponent(ref)}`);
    }

    if (method !== 'GET' && method !== 'HEAD') {
      return sendJson(res, 405, { error: 'method_not_allowed' });
    }

    if (pathname === '/thank-you') {
      const ref = String(parsed.searchParams.get('ref') || 'APP-2026-0001');
      return sendHtml(res, 200, thankYouHtml(ref), { 'Set-Cookie': freshCookieHeader() });
    }

    if (pathname === '/already-applied') {
      const ref = String(parsed.searchParams.get('ref') || 'APP-2025-0999');
      return sendHtml(res, 200, alreadyAppliedHtml(ref), { 'Set-Cookie': freshCookieHeader() });
    }

    if (pathname === '/' || pathname === '/index.html') {
      const indexPath = path.join(MOCK_DIR, 'index.html');
      try {
        const html = await fsp.readFile(indexPath, 'utf8');
        return sendHtml(res, 200, html, { 'Set-Cookie': freshCookieHeader() });
      } catch {
        return sendHtml(res, 200, indexFallbackHtml('Fixture index is missing.'), {
          'Set-Cookie': freshCookieHeader(),
        });
      }
    }

    if (pathname.endsWith('/')) {
      return sendJson(res, 404, { error: 'not_found', path: pathname });
    }

    const filePath = safeResolveStatic(pathname);
    if (!filePath) return sendJson(res, 404, { error: 'not_found', path: pathname });
    const ext = path.extname(filePath).toLowerCase();
    if (!CONTENT_TYPES[ext]) {
      return sendJson(res, 404, { error: 'not_found', path: pathname });
    }
    try {
      const body = await fsp.readFile(filePath);
      res.writeHead(200, {
        'Content-Type': CONTENT_TYPES[ext],
        'Content-Length': body.length,
        'Cache-Control': 'no-store',
        ...(ext === '.html' ? { 'Set-Cookie': freshCookieHeader() } : {}),
      });
      res.end(body);
      return undefined;
    } catch {
      return sendJson(res, 404, { error: 'not_found', path: pathname });
    }
  }

  const server = http.createServer((req, res) => {
    const started = Date.now();
    handle(req, res)
      .catch((err) => {
        if (!res.headersSent) {
          sendJson(res, 500, { error: `mock_server_error: ${err && err.message ? err.message : err}` });
        } else {
          try {
            res.end();
          } catch {
            /* ignore */
          }
        }
      })
      .finally(() => {
        if (!quiet) {
          log(`${req.method} ${req.url} -> ${res.statusCode} (${Date.now() - started}ms)`);
        }
      });
  });

  return new Promise((resolve, reject) => {
    const onError = (err) => {
      reject(
        new Error(
          `mock-ats server failed to listen on ${host}:${port}: ${err && err.message ? err.message : err}. ` +
            'Is another mock server already running? Set PORT to a free port.'
        )
      );
    };
    server.once('error', onError);
    server.listen(port, host, () => {
      server.removeListener('error', onError);
      const address = server.address();
      const actualPort = address && typeof address === 'object' ? address.port : port;
      log(`listening on http://${host}:${actualPort}`);
      resolve({
        server,
        port: actualPort,
        host,
        url: `http://${host}:${actualPort}`,
        state,
        reset: resetState,
        close: () =>
          new Promise((resolveClose) => {
            server.close(() => resolveClose());
            server.closeAllConnections?.();
          }),
      });
    });
  });
}

const isMain =
  process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1]);

if (isMain) {
  startMockServer()
    .then((svc) => {
      console.log(`[mock-ats] ready: ${svc.url} (fixtures: ${path.join(__dirname, 'mock-ats')})`);
      const shutdown = () => {
        console.log('[mock-ats] shutting down');
        svc.close().finally(() => process.exit(0));
      };
      process.on('SIGINT', shutdown);
      process.on('SIGTERM', shutdown);
    })
    .catch((err) => {
      console.error(`[mock-ats] fatal: ${err && err.message ? err.message : err}`);
      process.exitCode = 1;
    });

  // Keep a reference so linting/imports cannot drop the mock state file handle.
  void fsSync;
}
