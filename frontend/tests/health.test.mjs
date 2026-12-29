import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const frontendRoot = path.resolve(__dirname, '..');

test('vite.config.ts binds 0.0.0.0:5173 and proxies /api and /ws to 127.0.0.1:8000', () => {
  const viteConfig = fs.readFileSync(path.join(frontendRoot, 'vite.config.ts'), 'utf8');
  assert.match(viteConfig, /host:\s*'0\.0\.0\.0'/);
  assert.match(viteConfig, /port:\s*5173/);
  assert.match(viteConfig, /'\/api'[\s\S]*target:\s*'http:\/\/127\.0\.0\.1:8000'/);
  assert.match(viteConfig, /'\/ws'[\s\S]*target:\s*'ws:\/\/127\.0\.0\.1:8000'/);
  assert.match(viteConfig, /ws:\s*true/);
});

test('App.tsx renders stealth health status and high-visibility DISCONNECTED state only', () => {
  const appSource = fs.readFileSync(path.join(frontendRoot, 'src', 'App.tsx'), 'utf8');
  assert.match(appSource, /Connected \/ Healthy/);
  assert.match(appSource, /DISCONNECTED/);
  assert.match(appSource, /api\.health/);
  // Exponential backoff caps at 3000ms per DESIGN Section 7
  assert.match(appSource, /MAX_BACKOFF_MS\s*=\s*3000/);
});
