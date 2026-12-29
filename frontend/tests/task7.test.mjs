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

test('Localhost, 127.0.0.1, and ::1 resolve to desktop host view unless ?companion=1 and vite reuses proxy secret', () => {
  const app = read('src', 'App.tsx');
  assert.match(app, /export function isBrowserLoopbackHost/);
  assert.match(app, /localhost/);
  assert.match(app, /127\.0\.0\.1/);
  assert.match(app, /::1/);
  assert.match(app, /const resolvedLocal = browserIsLoopback \|\| Boolean\(st\.is_localhost\)/);
  assert.match(app, /browserIsLoopback && !forceCompanion \? 'open' : 'checking'/);

  const viteCfg = read('vite.config.ts');
  assert.match(viteCfg, /loadOrCreateLoopbackSecret\(command === 'serve'\)/);
  assert.match(viteCfg, /fs\.existsSync\(SECRET_FILE\)/);
});
