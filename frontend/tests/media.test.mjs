import { test } from 'node:test';
import assert from 'node:assert/strict';
import { channelChoice, channelPresets, presets } from '../src/functions/downloadOptions.ts';
test('Only an explicit choice overrides application settings', () => {
  assert.equal(channelChoice(null), 'Use application settings');
  assert.equal(channelChoice('ba[language=en]'), 'Custom');
  assert.equal(channelChoice('bv*+ba/b'), 'Maximum quality');
  assert.equal(channelPresets.filter(p => p.format === null).length, 1);
});
test('Audio uses a separate AAC track with no video fallback', () => {
  const audio = presets.find(p => p.name === 'Audio only (AAC)');
  assert.equal(audio.format, 'ba[ext=m4a][acodec^=mp4a]');
  assert.equal(channelChoice(audio.format), audio.name);
});
