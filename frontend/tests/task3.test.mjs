import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcRoot = path.resolve(__dirname, '..', 'src');

test('PreShoeSetup includes all classic 7-seat rule toggles (S17/H17, 3:2/6:5, US Peek/ENHC, DAS, LS, RSA, Max Splits 2-4)', () => {
  const setupSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'setup', 'PreShoeSetup.tsx'),
    'utf8'
  );
  assert.match(setupSrc, /rule-s17/);
  assert.match(setupSrc, /rule-h17/);
  assert.match(setupSrc, /rule-payout-32/);
  assert.match(setupSrc, /rule-payout-65/);
  assert.match(setupSrc, /rule-us-peek/);
  assert.match(setupSrc, /rule-enhc/);
  assert.match(setupSrc, /rule-das/);
  assert.match(setupSrc, /rule-ls/);
  assert.match(setupSrc, /rule-rsa/);
  assert.match(setupSrc, /MAX_SPLIT_OPTIONS:\s*Array<2 \| 3 \| 4>\s*=\s*\[2,\s*3,\s*4\]/);
});

test('TurnDecisionPanel displays Basic Strategy, Active Index, Final Decision, and + Add Split', () => {
  const decSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'TurnDecisionPanel.tsx'),
    'utf8'
  );
  assert.match(decSrc, /Basic Strategy/);
  assert.match(decSrc, /Active Index:/);
  assert.match(decSrc, /Final Decision/);
  assert.match(decSrc, /\+ Add Split/);
  assert.match(decSrc, /Next Hand/);
});

test('Multi-box Mark My Box(es) and Bust/Terminal Hand Lock are wired across LiveDashboard, TableBoxes, and ManualNumpad', () => {
  const liveSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'LiveDashboard.tsx'),
    'utf8'
  );
  const boxesSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'TableBoxes.tsx'),
    'utf8'
  );
  const padSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'ManualNumpad.tsx'),
    'utf8'
  );

  // Multi-box strip & cycling
  assert.match(boxesSrc, /Mark My Box\(es\):/);
  assert.match(boxesSrc, /quick-my-box-/);
  assert.match(liveSrc, /myList\.length > 1 && myList\.includes\(targetSeatId\)/);

  // Bust / Terminal Hand Lock
  assert.match(liveSrc, /Hand Busted/);
  assert.match(liveSrc, /if \(targetLockReason\) return;/);
  assert.match(padSrc, /hand-locked-banner/);
  assert.match(padSrc, /disabled=\{isLocked( \|\| [^}]+)?\}/);

  // Split WS message
  assert.match(liveSrc, /'add_split_hand'/);
  assert.match(liveSrc, /'select_hand'/);
});
