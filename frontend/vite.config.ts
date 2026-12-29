import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import crypto from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const SECRET_HEADER = 'x-proxy-loopback-secret';
const LOOPBACK_PEERS = new Set(['127.0.0.1', '::1', '::ffff:127.0.0.1']);
const SECRET_FILE = path.resolve(HERE, '..', 'backend', 'data', '.proxy_loopback_secret');

// Owner-only loopback secret shared between Vite's dev proxy and FastAPI (`backend/data/.proxy_loopback_secret`).
// Reuses an existing valid secret file on disk so running `vite build` or restarting one process never
// invalidates an already-running Vite dev server's proxy header.
function loadOrCreateLoopbackSecret(writeIfMissing: boolean): string {
  if (process.env.BJ_PROXY_LOOPBACK_SECRET) {
    return process.env.BJ_PROXY_LOOPBACK_SECRET;
  }
  try {
    if (fs.existsSync(SECRET_FILE)) {
      const existing = fs.readFileSync(SECRET_FILE, 'utf8').trim();
      if (existing.length > 0) {
        return existing;
      }
    }
  } catch {
    // Fall through to generate a fresh secret.
  }

  const generated = crypto.randomBytes(32).toString('hex');
  if (writeIfMissing) {
    try {
      fs.mkdirSync(path.dirname(SECRET_FILE), { recursive: true });
      fs.writeFileSync(SECRET_FILE, generated, { mode: 0o600 });
      fs.chmodSync(SECRET_FILE, 0o600);
    } catch {
      // Backend not co-located: desktop will rely on BJ_PROXY_LOOPBACK_SECRET env var if needed.
    }
  }
  return generated;
}

type ProxyLike = {
  on: (
    evt: string,
    cb: (
      proxyReq: { removeHeader: (n: string) => void; setHeader: (n: string, v: string) => void },
      req: { socket?: { remoteAddress?: string } }
    ) => void
  ) => void;
};

function attachLoopbackSecret(proxy: ProxyLike, secret: string): void {
  const handler = (
    proxyReq: { removeHeader: (n: string) => void; setHeader: (n: string, v: string) => void },
    req: { socket?: { remoteAddress?: string } }
  ) => {
    // Always drop any client-supplied copy, then add ours only for real loopback peers.
    proxyReq.removeHeader(SECRET_HEADER);
    const peer = (req.socket?.remoteAddress ?? '').trim().toLowerCase();
    if (LOOPBACK_PEERS.has(peer) || peer.startsWith('127.')) {
      proxyReq.setHeader(SECRET_HEADER, secret);
    }
  };
  proxy.on('proxyReq', handler);
  proxy.on('proxyReqWs', handler);
}

export default defineConfig(({ command }) => {
  const loopbackSecret = loadOrCreateLoopbackSecret(command === 'serve');
  return {
    plugins: [react()],
    server: {
      host: '0.0.0.0',
      port: 5173,
      proxy: {
        '/api': {
          target: 'http://127.0.0.1:8000',
          changeOrigin: false,
          xfwd: true,
          configure: (proxy) => attachLoopbackSecret(proxy as unknown as ProxyLike, loopbackSecret),
        },
        '/ws': {
          target: 'ws://127.0.0.1:8000',
          ws: true,
          changeOrigin: false,
          xfwd: true,
          configure: (proxy) => attachLoopbackSecret(proxy as unknown as ProxyLike, loopbackSecret),
        },
      },
    },
  };
});
