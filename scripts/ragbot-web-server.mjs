#!/usr/bin/env node
/**
 * Production web server for Ragbot.
 *
 * Serves:
 *   /            -> apps/dashboard/dist (SPA fallback to index.html)
 *   /widget/*    -> apps/chat-widget/dist
 *   /api/*       -> proxied to the FastAPI backend (including SSE streams)
 *
 * Environment:
 *   WEB_PORT      Listen port (default: 8080)
 *   WEB_HOST      Listen host (default: 0.0.0.0)
 *   API_UPSTREAM  Backend origin (default: http://127.0.0.1:8000)
 */

import http from 'node:http';
import { createReadStream, existsSync, statSync } from 'node:fs';
import { extname, join, normalize, resolve, sep } from 'node:path';
import { fileURLToPath } from 'node:url';

const ROOT = resolve(fileURLToPath(new URL('..', import.meta.url)));
const DASHBOARD_DIR = join(ROOT, 'apps', 'dashboard', 'dist');
const WIDGET_DIR = join(ROOT, 'apps', 'chat-widget', 'dist');
const WEB_PORT = Number(process.env.WEB_PORT || 8080);
const WEB_HOST = process.env.WEB_HOST || '0.0.0.0';
const API_UPSTREAM = new URL(process.env.API_UPSTREAM || 'http://127.0.0.1:8000');

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'text/javascript; charset=utf-8',
  '.mjs': 'text/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.map': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.jpeg': 'image/jpeg',
  '.webp': 'image/webp',
  '.gif': 'image/gif',
  '.ico': 'image/x-icon',
  '.woff': 'font/woff',
  '.woff2': 'font/woff2',
  '.ttf': 'font/ttf',
  '.wasm': 'application/wasm',
  '.txt': 'text/plain; charset=utf-8',
};

function contentType(path) {
  return MIME_TYPES[extname(path).toLowerCase()] || 'application/octet-stream';
}

function sendJson(response, statusCode, payload) {
  const body = JSON.stringify(payload);
  response.writeHead(statusCode, {
    'content-type': 'application/json; charset=utf-8',
    'content-length': Buffer.byteLength(body),
  });
  response.end(body);
}

function resolveInside(baseDir, relativePath) {
  const decoded = decodeURIComponent(relativePath);
  const relative = normalize(decoded).replace(/^([/\\])+/, '');
  const target = resolve(baseDir, relative);
  const base = resolve(baseDir);
  if (target !== base && !target.startsWith(base + sep)) return null;
  return target;
}

function serveFile(response, filePath, cacheControl) {
  const stats = statSync(filePath);
  if (!stats.isFile()) return false;
  response.writeHead(200, {
    'content-type': contentType(filePath),
    'content-length': stats.size,
    'cache-control': cacheControl,
  });
  createReadStream(filePath).pipe(response);
  return true;
}

function serveStatic(request, response, baseDir, relativePath, spaFallback) {
  if (!existsSync(baseDir)) {
    sendJson(response, 503, { detail: 'Frontend build is missing. Run the build command first.' });
    return;
  }
  const target = resolveInside(baseDir, relativePath);
  if (!target) {
    sendJson(response, 400, { detail: 'Invalid path.' });
    return;
  }
  if (existsSync(target) && statSync(target).isFile()) {
    const cache = target.endsWith('.html') ? 'no-cache' : 'public, max-age=3600';
    serveFile(response, target, cache);
    return;
  }
  if (spaFallback && !extname(target)) {
    const index = join(baseDir, 'index.html');
    if (existsSync(index)) {
      serveFile(response, index, 'no-cache');
      return;
    }
  }
  sendJson(response, 404, { detail: 'Not found.' });
}

function proxyApi(request, response) {
  const headers = {
    ...request.headers,
    host: API_UPSTREAM.host,
    'x-forwarded-host': request.headers.host || '',
    'x-forwarded-proto': request.headers['x-forwarded-proto'] || 'http',
  };
  const upstream = http.request(
    {
      protocol: API_UPSTREAM.protocol,
      hostname: API_UPSTREAM.hostname,
      port: API_UPSTREAM.port || (API_UPSTREAM.protocol === 'https:' ? 443 : 80),
      method: request.method,
      path: request.url,
      headers,
    },
    (upstreamResponse) => {
      response.writeHead(upstreamResponse.statusCode || 502, upstreamResponse.headers);
      upstreamResponse.pipe(response);
    },
  );
  upstream.on('error', () => {
    if (!response.headersSent) {
      sendJson(response, 502, { detail: 'API is unavailable.' });
    } else {
      response.destroy();
    }
  });
  request.on('aborted', () => upstream.destroy());
  request.pipe(upstream);
}

const server = http.createServer((request, response) => {
  const rawUrl = request.url || '/';
  const pathname = rawUrl.split('?')[0];

  if (pathname.startsWith('/api/')) {
    proxyApi(request, response);
    return;
  }
  if (pathname === '/widget') {
    response.writeHead(308, { location: `/widget/${rawUrl.includes('?') ? `?${rawUrl.split('?')[1]}` : ''}` });
    response.end();
    return;
  }
  if (pathname.startsWith('/widget/')) {
    const relativePath = rawUrl.slice('/widget'.length);
    serveStatic(request, response, WIDGET_DIR, relativePath, true);
    return;
  }
  serveStatic(request, response, DASHBOARD_DIR, pathname, request.method === 'GET');
});

server.requestTimeout = 0;
server.headersTimeout = 0;
server.keepAliveTimeout = 65000;
server.listen(WEB_PORT, WEB_HOST, () => {
  console.log(`Ragbot web server listening on http://${WEB_HOST}:${WEB_PORT}`);
  console.log(`API upstream: ${API_UPSTREAM.origin}`);
});

function shutdown() {
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 5000).unref();
}

process.on('SIGTERM', shutdown);
process.on('SIGINT', shutdown);
