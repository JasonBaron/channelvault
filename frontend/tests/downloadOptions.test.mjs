import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  changeUnit,
  initialOptions,
  parseOptions,
  recentLimitLabel,
  percentageLimit,
  limitText,
  presets,
} from '../src/functions/downloadOptions.ts';

const saved = {
  format: 'bv*+ba/b',
  format_sort: 'res,codec:h264',
  limit_speed: 25000,
  limit_percent: null,
  limit_reference_mbps: null,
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

test('percentage uses measured Mbps, not advertised speed, and rounds down', () => {
  assert.equal(percentageLimit(764.047, '10'), 9326);
  assert.equal(percentageLimit(3000, '10'), 36621);
  assert.equal(percentageLimit(1024, '12.5'), 15625);
  assert.equal(percentageLimit(1024, '100'), 125000);
  for (const value of ['', '0', '-1', '100.1', '1e1', 'infinity', '  '])
    assert.equal(percentageLimit(1000, value), null);
  assert.equal(percentageLimit(0.01, '10'), null);
});
test('applying a percentage only changes the cap and preserves maximum quality', () => {
  const max = { ...saved, format_sort: null };
  const target = percentageLimit(764.047, '10');
  const { values, error } = parseOptions({
    ...initialOptions(max),
    limit: limitText(target, 'Mbps'),
  });
  assert.equal(error, '');
  assert.deepEqual(values, { ...max, limit_speed: target });
});

test('queue issues distinguish access restrictions from temporary failures', async () => {
  const { queueIssue } = await import('../src/functions/queueIssue.ts');
  for (const [message, label] of [
    ['Private video. If the owner has granted you access, please sign in', 'Private'],
    ['Join this channel to get access to members-only content', 'Members only'],
    ['This requires YouTube Premium', 'Premium required'],
    ['Sign in to confirm your age', 'Sign-in required'],
    ['Video unavailable', 'Unavailable'],
    ['HTTP Error 429: Too many requests', 'Temporary error'],
    ['Unexpected extractor response', 'Download failed'],
  ])
    assert.equal(queueIssue(message)[0], label);
});

test('the same field accepts a typed share or defaults to 10 after the unit switch', () => {
  const selected = changeUnit(custom, '%');
  assert.equal(selected.limit, '10');
  assert.match(parseOptions(selected).error, /Test server speed/);
  assert.equal(changeUnit(selected, 'Mbps').limit, '204.8');
  const entered = changeUnit({ ...custom, limit: '12.5', typed: true, reference: 1024 }, '%');
  assert.equal(entered.limit, '12.5');
  assert.equal(parseOptions(entered).values.limit_speed, 15625);
});

test('saved percentage survives reload, editing and retesting without changing quality', () => {
  const max = { ...saved, format_sort: null };
  const input = changeUnit({ ...initialOptions(max), reference: 764.047 }, '%');
  const { values, error } = parseOptions(input);
  assert.equal(error, '');
  assert.deepEqual(values, {
    ...max,
    limit_speed: 9326,
    limit_percent: 10,
    limit_reference_mbps: 764.047,
  });
  const loaded = initialOptions(values);
  assert.equal(loaded.unit, '%');
  assert.equal(loaded.limit, '10');
  assert.deepEqual(parseOptions(loaded).values, values);
  assert.equal(parseOptions({ ...loaded, limit: '20' }).values.limit_speed, 18653);
  const retest = { ...loaded, reference: 3000 };
  assert.equal(parseOptions(retest).values.limit_speed, 36621);
  assert.equal(parseOptions(retest).values.limit_percent, 10);
  const fixed = changeUnit(retest, 'KiB/s');
  assert.equal(fixed.limit, '36621');
  assert.deepEqual(parseOptions(fixed).values, { ...max, limit_speed: 36621 });
});

test('percentage cap validation includes precision, zero rates and retry conflicts', () => {
  const relative = { ...changeUnit(custom, '%'), reference: 1024 };
  for (const limit of ['', '0', 'NaN', '100.01', '0.123', '-10', '0.01'])
    assert.ok(parseOptions({ ...relative, limit }).error);
  assert.match(parseOptions({ ...relative, threshold: '12500' }).error, /retry threshold/);
  assert.equal(parseOptions({ ...relative, threshold: '12499' }).error, '');
});

test('changing 10% to 5% reuses the measured average and preserves the verified settings', () => {
  const input = changeUnit({ ...custom, reference: 764.674 }, '%');
  const first = parseOptions(input).values;
  const next = parseOptions({ ...input, limit: '5' }).values;
  assert.equal(next.limit_speed, 4667);
  assert.equal(recentLimitLabel(first, next, 764.674), 'Save 5% limit');
  assert.equal(recentLimitLabel(first, next), null);
  assert.equal(recentLimitLabel(first, next, 700), null);
  assert.equal(recentLimitLabel(next, next, 764.674), null);
  assert.equal(recentLimitLabel(next, saved, 764.674), null);
  assert.equal(
    recentLimitLabel(first, { ...next, format_sort: null }, 764.674),
    'Save quality and speed',
  );
  assert.equal(
    recentLimitLabel(first, { ...next, throttledratelimit: 101 }, 764.674),
    'Save quality and speed',
  );
});

test('speed limits accept leading decimals and reject malformed or very long numbers', () => {
  assert.equal(parse({ limit: '.5', threshold: '' }).values.limit_speed, 61);
  for (const limit of ['1.', '1.2.3', '.', '1'.repeat(50000) + 'x']) {
    assert.ok(parse({ limit, threshold: '' }).error);
  }
});
