export type Item = { id: string; title: string; date: string; position: number; count: number };
export type List = { name: string; history: boolean; skipped: number; rows: Item[] };
const valid = /^[A-Za-z0-9_-]{11}$/;

export function youtubeId(raw: unknown) {
  if (typeof raw !== 'string') return '';
  try {
    const url = new URL(raw);
    if (!['https:', 'http:'].includes(url.protocol)) return '';
    const [, kind, id] = url.pathname.split('/');
    let value = '';
    if (url.hostname === 'youtu.be') value = kind;
    if (
      ['www.youtube.com', 'youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(
        url.hostname,
      )
    ) {
      if (kind === 'watch') value = url.searchParams.get('v') || '';
      if (['shorts', 'live', 'embed'].includes(kind)) value = id;
    }
    return valid.test(value) ? value : '';
  } catch {
    return '';
  }
}

// Only extract link targets from HTML. Never render or load exported markup.
function* links(text: string) {
  for (const m of text.matchAll(/<a\s[^>]*?\bhref\s*=\s*["']([^"']+)["']/gi)) {
    const titleUrl = m[1].replaceAll('&amp;', '&');
    if (/\/watch\?|\/shorts\/|\/live\/|youtu\.be\//i.test(titleUrl)) yield { titleUrl };
  }
}

function history(name: string, text: string): List {
  const json = name.toLowerCase().endsWith('.json');
  const events = json ? JSON.parse(text) : links(text);
  if (json && !Array.isArray(events)) throw Error('Expected a list of watch events.');
  const rows = new Map<string, Item>();
  let skipped = 0,
    position = 0;
  for (const entry of events) {
    position++;
    const id = youtubeId(entry?.titleUrl);
    if (!id) {
      skipped++;
      continue;
    }
    const date =
      typeof entry.time === 'string' && Number.isFinite(Date.parse(entry.time))
        ? new Date(entry.time).toISOString()
        : '';
    const prior = rows.get(id);
    if (prior) {
      prior.count++;
      if (date > prior.date) prior.date = date;
    } else
      rows.set(id, {
        id,
        title:
          typeof entry.title === 'string' ? entry.title.replace(/^Watched /, '').slice(0, 240) : '',
        date,
        position,
        count: 1,
      });
  }
  if (!rows.size) throw Error('No recognizable YouTube video links found.');
  return { name, history: true, skipped, rows: [...rows.values()] };
}

function* csv(text: string) {
  let row: string[] = [],
    cell = '',
    quoted = false;
  for (let i = 0; i <= text.length; i++) {
    const c = text[i];
    if (c === '"') {
      if (quoted && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else quoted = !quoted;
    } else if (c === undefined || (!quoted && (c === ',' || c === '\n' || c === '\r'))) {
      row.push(cell.trim());
      cell = '';
      if (c !== ',') {
        if (row.some(Boolean)) yield row;
        row = [];
      }
    } else cell += c;
  }
  if (quoted) throw Error('Incomplete CSV row.');
}

export function readExport(name: string, source: string): List {
  const text = source.replace(/^\uFEFF/, '');
  if (/^watch-history(?:\s*\(\d+\))?\.(json|html?)$/i.test(name)) return history(name, text);
  if (!/\.csv$/i.test(name))
    throw Error('Choose watch-history.json, watch-history.html or playlist CSV files.');
  const rows: Item[] = [];
  let column = -1,
    time = -1,
    skipped = 0,
    position = 0;
  for (const cells of csv(text)) {
    const header = cells.map(v => v.toLowerCase());
    if (header.includes('video id')) {
      column = header.indexOf('video id');
      time = header.indexOf('playlist video creation timestamp');
      continue;
    }
    if (column < 0) continue;
    position++;
    const id = cells[column];
    if (!id || !valid.test(id)) {
      skipped++;
      continue;
    }
    rows.push({ id, position, date: cells[time] || '', title: '', count: 1 });
  }
  if (column < 0) throw Error('No Video ID column. Select an individual playlist CSV.');
  return { name, history: false, skipped, rows };
}

export function classify(list: List, states: Record<string, string>) {
  const counts: Record<string, number> = {};
  let repeated = 0;
  const seen = new Set<string>();
  const rows = list.rows.map(row => {
    const status = Object.hasOwn(states, row.id) ? states[row.id] : 'Missing';
    counts[status] = (counts[status] || 0) + 1;
    repeated += row.count - (seen.has(row.id) ? 0 : 1);
    seen.add(row.id);
    return { ...row, status };
  });
  return { ...list, rows, counts, repeated };
}
