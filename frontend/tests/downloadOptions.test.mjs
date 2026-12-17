import { test } from 'node:test';
import assert from 'node:assert/strict';
import { initialOptions, parseOptions, presets } from '../src/functions/downloadOptions.ts';

const saved = {
  format: 'bv*+ba/b',
  format_sort: 'res,codec:h264',
  limit_speed: 25000,
  throttledratelimit: 100,
};
const custom = initialOptions(saved);
const parse = patch => parseOptions({ ...custom, ...patch });
test('preserves custom sort and exact KiB/s after conversion', () => {
  assert.equal(custom.preset, 'Custom');
  assert.equal(custom.limit, '204.8');
  assert.deepEqual(parse({}).values, saved);
  assert.equal(parse({ limit: '100' }).values.limit_speed, 12207);
});
test('presets reset sort, round trip and leave custom fields available', () => {
  for (const preset of presets) {
    const { values } = parse({ preset: preset.name });
    assert.equal(values.format_sort, null);
    assert.equal(values.format, preset.format);
    assert.equal(initialOptions(values).preset, preset.name);
  }
  assert.equal(parse({ preset: 'Maximum quality' }).values.format, 'bv*+ba/b');
  assert.equal(parse({ sort: ' ' }).values.format_sort, null);
});
test('blank limits and thresholds turn them off', () => {
  const { values, error } = parse({ limit: '', threshold: '' });
  assert.equal(error, '');
  assert.equal(values.limit_speed, null);
  assert.equal(values.throttledratelimit, null);
});
test('rejects invalid inputs and retry thresholds at or above cap', () => {
  for (const limit of ['0', '-1', '1e3', '1,000', 'NaN', '1.5', ' '])
    assert.ok(parse({ limit, unit: 'KiB/s', threshold: '' }).error);
  for (const threshold of ['0', '-2', '.3', '25000', '25001'])
    assert.ok(parse({ threshold }).error);
  assert.equal(parse({ threshold: '24999' }).error, '');
});
