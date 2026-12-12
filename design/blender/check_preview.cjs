// Pure JavaScript checks for the local viewer. No browser automation or network.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const assetDir = path.resolve(__dirname, '../assets');
const html = fs.readFileSync(path.join(assetDir, 'animation-preview.html'), 'utf8');
const code = html.match(/<script>([\s\S]*?)<\/script>/)[1];
function environment(search = '', osReduced = false) {
  const elements = Object.fromEntries(['stage', 'toggle', 'seek', 'status'].map(name => [name, {
    dataset: {}, disabled: true, value: 0, listeners: {},
    addEventListener(event, fn) { this.listeners[event] = fn; },
    getContext() { return { clearRect() {}, drawImage() {} }; }
  }]));
  const media = { matches: osReduced, addEventListener(event, fn) { this.change = fn; } };
  const raf = new Map(); let id = 0;
  const document = { hidden: false, listeners: {},
    querySelector(selector) { return elements[selector.slice(1)]; },
    addEventListener(event, fn) { this.listeners[event] = fn; }
  };
  class Image { set src(value) { this.onload(); } }
  const sandbox = { URLSearchParams, location: { search }, matchMedia: () => media,
    document, Image, window: {}, performance: { now: () => 0 },
    requestAnimationFrame(fn) { raf.set(++id, fn); return id; },
    cancelAnimationFrame(key) { raf.delete(key); }
  };
  vm.runInNewContext(code, sandbox);
  function tick(time) { const entries = [...raf.values()]; raf.clear(); entries.forEach(fn => fn(time)); }
  return { elements, media, raf, document, sandbox, tick };
}
const frozen = environment('?t=1');
assert.equal(frozen.elements.stage.dataset.frame, 12);
assert.equal(frozen.elements.status.textContent, 'Frozen preview');
assert.equal(frozen.raf.size, 0);
for (const sample of [environment('?t=1&reduce=1'), environment('?t=1', true)]) {
  assert.equal(sample.elements.stage.dataset.frame, 0);
  assert.equal(sample.elements.toggle.disabled, true);
  assert.equal(sample.elements.seek.disabled, true);
  assert.equal(sample.raf.size, 0);
}
const playback = environment();
playback.tick(1000);
assert.equal(playback.elements.stage.dataset.frame, 12);
playback.elements.toggle.listeners.click();
assert.equal(playback.raf.size, 0);
assert.equal(playback.elements.status.textContent, 'Paused');
playback.elements.toggle.listeners.click();
playback.tick(2000);
assert.equal(playback.elements.stage.dataset.frame, 0);
assert.equal(playback.elements.status.textContent, 'Complete · resting pose');
assert.equal(playback.raf.size, 0);
playback.elements.toggle.listeners.click();
playback.media.matches = true;
playback.media.change();
assert.equal(playback.raf.size, 0);
assert.equal(playback.elements.stage.dataset.reduced, 'true');
playback.media.matches = false;
playback.media.change();
assert.equal(playback.elements.toggle.disabled, false);
assert.equal(playback.raf.size, 0); // Live preference changes never restart motion.
playback.elements.seek.value = 18;
playback.elements.seek.listeners.input();
assert.equal(playback.elements.stage.dataset.frame, 18);
playback.elements.toggle.listeners.click();
playback.document.hidden = true;
playback.document.listeners.visibilitychange();
assert.equal(playback.raf.size, 0);
const result = { passed: true, cases: ['frozen pose', 'forced reduced motion',
  'OS reduced motion', 'play/pause', 'single-play stop', 'live preference changes',
  'scrubbing', 'hidden-page pause'],
  scope: 'Pure JS harness; browser visual screenshots blocked by local-file URL policy.' };
fs.writeFileSync(path.join(assetDir, 'preview-logic-validation.json'), JSON.stringify(result, null, 2));
console.log(JSON.stringify(result, null, 2));
