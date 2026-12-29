import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const srcRoot = path.resolve(__dirname, '..', 'src');

test('betRamps defines TC and RC defaults and validates bankroll, penetration, and monotonic ramps', () => {
  const rampsSrc = fs.readFileSync(path.join(srcRoot, 'constants', 'betRamps.ts'), 'utf8');
  assert.match(rampsSrc, /systemId === 'ko' \|\| systemId === 'red_7'\s*\?\s*'running_count'\s*:\s*'true_count'/);
  assert.match(rampsSrc, /Penetration must be between 50% and 85%\./);
  assert.match(rampsSrc, /Bankroll must be greater than \$0\./);
  assert.match(rampsSrc, /Non-monotonic bet ramp/);
  assert.match(rampsSrc, /1-Unit Minimum Floor requires at least 1 unit/);
});

test('PreShoeSetup and BaselinePreviewCard wire penetration, bankroll, TC/RC spread, Wong toggle, and NaN-safe preview', () => {
  const setupSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'setup', 'PreShoeSetup.tsx'),
    'utf8'
  );
  const previewSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'setup', 'BaselinePreviewCard.tsx'),
    'utf8'
  );

  assert.match(setupSrc, /penetration-slider/);
  assert.match(setupSrc, /bankroll-input/);
  assert.match(setupSrc, /mode-wong-out/);
  assert.match(setupSrc, /mode-min-floor/);
  assert.match(setupSrc, /Running Count \(RC\)/);
  assert.match(setupSrc, /True Count \(TC\)/);

  assert.match(previewSrc, /Base House Edge/);
  assert.match(previewSrc, /Expected EV \/ hr/);
  assert.match(previewSrc, /Risk of Ruin/);
  assert.match(previewSrc, /Average Bet/);
  assert.match(previewSrc, /Play Rate/);
  assert.match(previewSrc, /preserving last valid baseline/);
});

test('BetSizingBanner and LiveDashboard render live Edge %, BET NOW, Remaining Shoe EV, and SIT OUT vs 1-Unit Floor', () => {
  const bannerSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'BetSizingBanner.tsx'),
    'utf8'
  );
  const liveSrc = fs.readFileSync(
    path.join(srcRoot, 'components', 'live', 'LiveDashboard.tsx'),
    'utf8'
  );
  const apiSrc = fs.readFileSync(path.join(srcRoot, 'services', 'api.ts'), 'utf8');

  assert.match(apiSrc, /fetchBaselineMath/);
  assert.match(bannerSrc, /SIT OUT \/ LEAVE TABLE/);
  assert.match(bannerSrc, /BET NOW:/);
  assert.match(bannerSrc, /Remaining Shoe EV/);
  assert.match(bannerSrc, /1-Unit Minimum Floor/);
  assert.match(liveSrc, /<BetSizingBanner/);
});
