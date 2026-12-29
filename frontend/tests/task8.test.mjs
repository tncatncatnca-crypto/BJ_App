import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const read = (...p) => fs.readFileSync(path.join(root, ...p), 'utf8');

test('Capture service: getDisplayMedia, onended, 1-in-flight, no disk writes', () => {
  const src = read('src/services/visionCapture.ts');
  assert.match(src, /getDisplayMedia/);
  assert.match(src, /onended/);
  assert.match(src, /inFlight/);
  assert.match(src, /\/ws\/vision/);
  assert.doesNotMatch(src, /localStorage|indexedDB|download/);
});

test('Setup exposes Calibrate Screen ROIs button and nickname input wired in App', () => {
  assert.match(read('src/components/setup/PreShoeSetup.tsx'), /Calibrate Screen ROIs\.\.\./);
  assert.match(read('src/components/setup/PreShoeSetup.tsx'), /player-nickname-input/);
  const app = read('src/App.tsx');
  assert.match(app, /CalibrationOverlay/);
  assert.match(app, /VisionCaptureService/);
  assert.match(app, /playOcrChime/);
  assert.match(app, /droppedMsg=\{droppedMsg\}/);
  assert.match(app, /player_nickname: nickname/);
});

test('Live OCR bar has Resume OCR and Mark My Box; overlay has Grab Card Template and Auto-Detect', () => {
  const bar = read('src/components/live/OcrStatusBar.tsx');
  assert.match(bar, /Resume OCR/);
  assert.match(bar, /Mark My Box/);
  assert.match(bar, /Nickname not detected/);
  const overlay = read('src/components/calibration/CalibrationOverlay.tsx');
  assert.match(overlay, /Grab Card Template/);
  assert.match(overlay, /Auto-Detect Table/);
  assert.match(overlay, /auto-detect-btn/);
  assert.match(read('src/services/api.ts'), /\/api\/vision\/auto-detect/);
});
