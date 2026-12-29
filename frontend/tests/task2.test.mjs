import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcRoot = path.resolve(__dirname, '..', 'src');

test('PreShoeSetup covers 4/6/8 decks (208/312/416 cards) and Start Live Shoe', () => {
  const setupSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'setup', 'PreShoeSetup.tsx'),
    'utf8'
  );
  assert.match(setupSrc, /decks:\s*4,\s*cards:\s*208/);
  assert.match(setupSrc, /decks:\s*6,\s*cards:\s*312/);
  assert.match(setupSrc, /decks:\s*8,\s*cards:\s*416/);
  assert.match(setupSrc, /Start Live Shoe/);
});

test('countingSystems defines all 6 systems, TC/RC modes, and Red 7 IRC/tags', () => {
  const csSrc = fs.readFileSync(path.join(srcRoot, 'constants', 'countingSystems.ts'), 'utf8');
  for (const id of ['hi_lo', 'wong_halves', 'zen', 'ko', 'tko', 'red_7']) {
    assert.match(csSrc, new RegExp(`id:\\s*'${id}'`));
  }
  assert.match(csSrc, /'4':\s*-12,\s*'6':\s*-20,\s*'8':\s*-28/); // KO IRC
  assert.match(csSrc, /'4':\s*-8,\s*'6':\s*-12,\s*'8':\s*-16/); // Red 7 IRC
});

test('ManualNumpad dynamically splits 7 into Red 7 (+1) and Black 7 (0) under Red 7', () => {
  const padSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'ManualNumpad.tsx'),
    'utf8'
  );
  assert.match(padSrc, /snapshot\.requires_red_7_color/);
  assert.match(padSrc, /Red 7 \(\+1\)/);
  assert.match(padSrc, /Black 7 \(0\)/);
  assert.match(padSrc, /Undo \(Z\)/);
  assert.match(padSrc, /New Shoe \(Shift\+R\)/);
});

test('LiveDashboard, TableBoxes, and CardEditPopover wire WS card entry, Undo, My Box, and in-place edit', () => {
  const liveSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'LiveDashboard.tsx'),
    'utf8'
  );
  const boxesSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'TableBoxes.tsx'),
    'utf8'
  );
  const popSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'CardEditPopover.tsx'),
    'utf8'
  );

  for (const wsType of [
    'manual_card',
    'undo_card',
    'edit_card',
    'new_round',
    'new_shoe',
    'toggle_active_seat',
    'toggle_my_box',
  ]) {
    assert.match(liveSrc, new RegExp(`'${wsType}'`));
  }
  assert.match(boxesSrc, /Mark My Box/);
  assert.match(popSrc, /Edit Card in Place/);
  assert.match(popSrc, /Remove Card/);
});
