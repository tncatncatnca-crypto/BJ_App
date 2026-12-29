import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcRoot = path.resolve(__dirname, '..', 'src');
const read = (...p) => fs.readFileSync(path.join(srcRoot, ...p), 'utf8');

test('side-bet defaults: Perfect Pairs 25/12/6 and 21+3 100/40/30/10/5', () => {
  const src = read('constants', 'sideBets.ts');
  assert.match(src, /perfect:\s*25,\s*colored:\s*12,\s*mixed:\s*6/);
  assert.match(src, /suited_trips:\s*100/);
  assert.match(src, /straight_flush:\s*40/);
  assert.match(src, /three_of_a_kind:\s*30/);
  assert.match(src, /straight:\s*10/);
  assert.match(src, /flush:\s*5/);
});

test('Setup has Side-Bet Paytables card with studio presets and custom multiplier inputs', () => {
  const card = read('components', 'setup', 'SideBetPaytableCard.tsx');
  assert.match(card, /side-bet-studio-/);
  assert.match(card, /Evolution/);
  assert.match(card, /Pragmatic Play/);
  assert.match(card, /pp-\$\{f\.key\}/);
  assert.match(card, /t3-\$\{f\.key\}/);
  assert.match(card, /insurance-enabled/);
  assert.match(read('components', 'setup', 'PreShoeSetup.tsx'), /<SideBetPaytableCard/);
});

test('App sends paytable overrides in shoe start; Live dashboard shows PASS / +EV BET badges', () => {
  const app = read('App.tsx');
  assert.match(app, /perfect_pairs: sideBets\.perfect_pairs/);
  assert.match(app, /twenty_one_plus_three: sideBets\.twenty_one_plus_three/);
  assert.match(app, /insurance_enabled: sideBets\.insurance_enabled/);
  assert.match(read('components', 'live', 'LiveDashboard.tsx'), /<SideBetBadges/);
  const badges = read('components', 'live', 'SideBetBadges.tsx');
  assert.match(badges, /Insurance/);
  assert.match(badges, /21\+3/);
  assert.match(badges, /Perfect Pairs/);
  assert.match(badges, /\+EV BET/);
});
