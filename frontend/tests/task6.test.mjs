import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcRoot = path.resolve(__dirname, '..', 'src');
const read = (...p) => fs.readFileSync(path.join(srcRoot, ...p), 'utf8');

test('ManualNumpad disables exhausted ranks with "0 left" but keeps Undo bound to can_undo only', () => {
  const src = read('components', 'live', 'ManualNumpad.tsx');
  assert.match(src, /rank_counts\?\.\[rank\]/);
  assert.match(src, /0 left/);
  assert.match(src, /isLocked \|\| leftOf\(rank\) <= 0/);
  assert.match(src, /disabled=\{!snapshot\.can_undo\}/);
});

test('PresetBar offers selector, Save, Save As and Delete and is wired into Setup', () => {
  const bar = read('components', 'setup', 'PresetBar.tsx');
  for (const id of ['preset-select', 'preset-save', 'preset-save-as', 'preset-delete']) {
    assert.match(bar, new RegExp(id));
  }
  const app = read('App.tsx');
  assert.match(app, /<PresetBar/);
  assert.match(app, /saveRulePreset/);
  assert.match(app, /saveSpread/);
  assert.match(app, /saveSideBet/);
});

test('HistoryView has table, totals, Incognito toggle and Wipe All History confirmation', () => {
  const src = read('components', 'history', 'HistoryView.tsx');
  assert.match(src, /history-table/);
  assert.match(src, /history-summary/);
  assert.match(src, /incognito-toggle/);
  assert.match(src, /Wipe All History/);
  assert.match(src, /wipe-confirm-modal/);
  assert.match(src, /wipe-include-presets/);
  assert.match(src, /api\.wipeSessions/);
});

test('End Shoe dialog sends net PnL + notes; App wires history nav and incognito', () => {
  const dlg = read('components', 'live', 'EndShoeDialog.tsx');
  assert.match(dlg, /end-shoe-pnl/);
  assert.match(dlg, /end-shoe-notes/);
  const app = read('App.tsx');
  assert.match(app, /api\.endShoe/);
  assert.match(app, /nav-history/);
  assert.match(app, /set_incognito/);
  assert.match(app, /incognito: incognitoPref/);
});
