import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { test } from 'node:test';

test('offline demo allows only its reviewed inline scripts and styles', () => {
  const html = readFileSync(new URL('../../docs/demo/index.html', import.meta.url), 'utf8');
  const policy = html.match(/http-equiv="Content-Security-Policy" content="([^"]+)"/)[1];
  assert.match(policy, /default-src 'none'/);
  assert.doesNotMatch(html, /\s(?:on\w+|style)="/i);
  for (const tag of ['script', 'style']) {
    const blocks = [...html.matchAll(new RegExp(`<${tag}>(.*?)</${tag}>`, 'gs'))];
    assert.ok(blocks.length);
    const hashes = blocks.map(
      ([, body]) => "'sha256-" + createHash('sha256').update(body).digest('base64') + "'",
    );
    const directive = policy.split('; ').find(part => part.startsWith(tag + '-src '));
    assert.equal(directive, [tag + '-src', ...hashes].join(' '));
  }
});
