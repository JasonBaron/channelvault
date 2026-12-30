import { test } from 'node:test';
import assert from 'node:assert/strict';
import { parsePalette, presets, variables } from '../src/functions/themes.ts';

const theme = presets.get('fjord.css');
test('built-in palettes round trip through the public JSON format', () => {
  for (const preset of presets.values()) {
    assert.deepEqual(parsePalette(JSON.stringify(preset)), preset);
    assert.equal(variables(preset)['--main-bg'], preset.background);
  }
});
test('only named v1 palettes and literal colors are imported', () => {
  for (const bad of [
    null,
    {},
    'a',
    [],
    { ...theme, version: 2 },
    { ...theme, name: '  ' },
    { ...theme, css: 'body {}' },
    { ...theme, button: 'url(https://example.invalid)' },
    { ...theme, button: '#abc' },
    { ...theme, accent: 5 },
    { ...theme, scheme: 'auto' },
  ]) {
    assert.throws(() => parsePalette(JSON.stringify(bad)));
  }
  assert.throws(() => parsePalette('{'), /JSON/);
  assert.throws(() => parsePalette(' '.repeat(4097)), /4 KiB/);
  assert.equal(parsePalette(JSON.stringify({ ...theme, name: '   Night   ' })).name, 'Night');
});
test('reject unreadable labels and mismatched schemes', () => {
  for (const overrides of [
    { button: '#FFFFFF' },
    { accent: theme.panel },
    { background: theme.text },
    { secondary: theme.background },
  ]) {
    assert.throws(() => parsePalette(JSON.stringify({ ...theme, ...overrides })), /contrast/);
  }
  assert.throws(() => parsePalette(JSON.stringify({ ...theme, scheme: 'light' })), /scheme/);
});
