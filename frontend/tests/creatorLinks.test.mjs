import { test } from 'node:test';
import assert from 'node:assert/strict';
import creatorLinks from '../src/functions/creatorLinks.ts';

test('Store and support links retain source order and referral details', () => {
  const shop = 'https://creator.example/item?ref=channel&campaign=a%2Fb#sizes';
  const links = creatorLinks(
    [
      'Official merch: ' + shop,
      'https://www.patreon.com/creator',
      'Shop: ' + shop,
      'https://youtube.com/@example/join',
      'https://ko-fi.com/creator',
    ].join('\n'),
  );
  assert.deepEqual(
    links.map(x => x.label),
    ['Store', 'Patreon', 'Membership', 'Ko-fi'],
  );
  assert.equal(links[0].href, shop);
  assert.equal(links[0].host, 'creator.example');
});

test('Recognizes direct storefronts without inventing destinations', () => {
  for (const href of [
    'https://store.creator.example',
    'https://creator.example/merch',
    'https://youtube.com/@creator/store',
    'https://creator.fourthwall.com/',
  ]) {
    assert.deepEqual(
      creatorLinks(href).map(x => x.label),
      ['Store'],
    );
  }
  assert.deepEqual(creatorLinks(null), []);
  assert.deepEqual(creatorLinks('Patreon and merch coming soon'), []);
});

test('Skips unrelated, insecure, malformed and misleading destinations', () => {
  for (const line of [
    'Store: http://example.com',
    'Store: javascript:alert(1)',
    'Store: https://localhost/',
    'Store: https://127.0.0.1',
    'Shop: https://youtube.com/redirect?q=test',
    'https://patreon.com.evil.example/foo',
    'Store: https://bad@shop.example.com/',
    'https://creator.example/blog',
    'https://',
    'Store: https://shop.example.com\\@another.example/',
  ]) {
    assert.deepEqual(creatorLinks(line), [], line);
  }
});

test('Publisher links include an explicit Store tab, preserve referrals and suppress duplicates', () => {
  const store = 'https://www.youtube.com/@creator/store';
  const support = 'https://patreon.com/sample?ref=creator';
  const result = creatorLinks(support, [
    store,
    support,
    'https://unrelated.example/',
    'javascript:alert(1)',
  ]);
  assert.deepEqual(
    result.map(x => x.href),
    [store, support],
  );
  assert.deepEqual(
    result.map(x => x.label),
    ['Store', 'Patreon'],
  );
});

test('Store labels handle whitespace, arrows and trailing punctuation', () => {
  const url = 'https://creator.example/item';
  assert.equal(creatorLinks('Merchandise link → ' + url + '...!')[0].href, url);
  assert.deepEqual(creatorLinks('Shop news ' + url), []);
});

test('parentheses around creator links preserve the destination and internal parentheses', () => {
  const url = 'https://ko-fi.com/creator';
  const shop = 'https://shop.example/product(blue)';
  assert.deepEqual(
    creatorLinks('(' + url + '). (' + shop + ')').map(item => item.href),
    [url, shop],
  );
  assert.equal(creatorLinks('(' + url)[0].href, url);
});
