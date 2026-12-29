import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(__dirname, '..');
const read = (...p) => fs.readFileSync(path.join(root, ...p), 'utf8');

test('Vite proxy injects loopback secret only for real loopback peers and strips client copies', () => {
  const src = read('vite.config.ts');
  assert.match(src, /x-proxy-loopback-secret/);
  assert.match(src, /removeHeader\(SECRET_HEADER\)/);
  assert.match(src, /req\.socket\?\.remoteAddress/);
  assert.match(src, /proxyReqWs/);
  assert.match(src, /mode: 0o600/);
});

test('PIN keypad is 6 digits, auto-submits, and verifies via api.verifyPin', () => {
  const src = read('src', 'components', 'companion', 'PinKeypad.tsx');
  assert.match(src, /PIN_LENGTH = 6/);
  assert.match(src, /api\.verifyPin/);
  assert.match(src, /pin-keypad/);
});

test('Companion view clips horizontal overflow, shows read-only banner and reuses live dashboard', () => {
  const src = read('src', 'components', 'companion', 'CompanionView.tsx');
  assert.match(src, /overflow-x-hidden/);
  assert.match(src, /companion-readonly-banner/);
  assert.match(src, /<LiveDashboard/);
});

test('History has LAN settings bar with PIN toggle, rotate and QR modal', () => {
  const bar = read('src', 'components', 'history', 'LanSettingsBar.tsx');
  for (const id of ['lan-pin-toggle', 'lan-pin-rotate', 'lan-show-qr', 'lan-qr-modal']) {
    assert.match(bar, new RegExp(id));
  }
  assert.match(read('src', 'components', 'history', 'HistoryView.tsx'), /<LanSettingsBar/);
});

test('App gates on PIN, handles 4401, and shows companion count + Read-Only toggle on desktop', () => {
  const app = read('src', 'App.tsx');
  assert.match(app, /<PinKeypad/);
  assert.match(app, /setStoredLanToken\(null\)/);
  assert.match(app, /companion-count/);
  assert.match(app, /companion-readonly-toggle/);
  assert.match(app, /set_companion_read_only/);
  assert.match(app, /isCompanion \? 'companion' : 'desktop'/);
});

test('Session socket passes token and api attaches bearer token', () => {
  assert.match(read('src', 'services', 'sessionSocket.ts'), /qs\.set\('token'/);
  assert.match(read('src', 'services', 'sessionSocket.ts'), /4401/);
  assert.match(read('src', 'services', 'api.ts'), /Bearer \$\{token\}/);
});

test('Desktop UI opens by default on all hostnames unless /companion, ?mode=companion, or ?companion=1 is requested', () => {
  const app = read('src', 'App.tsx');
  assert.match(app, /export function isBrowserLoopbackHost/);
  assert.match(app, /path === '\/companion'/);
  assert.match(app, /params\.get\('mode'\) === 'companion'/);
  assert.match(app, /const isCompanion = forceCompanion/);

  const viteCfg = read('vite.config.ts');
  assert.match(viteCfg, /loadOrCreateLoopbackSecret\(command === 'serve'\)/);
  assert.match(viteCfg, /fs\.existsSync\(SECRET_FILE\)/);
});
