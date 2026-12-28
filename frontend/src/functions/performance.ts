export const endpoint = '/api/stats/performance/';
export const sampleUrl = endpoint + 'sample/';
export const labels = {
  api: 'API requests',
  browser: 'Browser performance',
  player: 'Player performance',
};
export type Group = keyof typeof labels;
export type Metrics = {
  hours: number;
  enabled: Record<Group, boolean>;
  totals: Record<string, number>;
};
export type Sample = { event: string; ms?: number };
export type Switches = Pick<Metrics['enabled'], 'browser' | 'player'>;

const fields = [
  'api',
  'api_ms',
  'server_error',
  'slow_api',
  'first_byte',
  'first_byte_ms',
  'page_load',
  'page_load_ms',
  'script_error',
  'startup',
  'startup_ms',
  'waiting',
  'media_error',
  'overlap',
];

export function average(totals: Metrics['totals'], key: string) {
  return totals[key] ? Math.round(totals[key + '_ms'] / totals[key]) + ' ms' : 'No samples';
}

export function report(data: Metrics, anonymize: boolean, build: string) {
  // Construct a new object. Never serialize arbitrary response or browser data.
  const totals = Object.fromEntries(
    fields.map(key => {
      const value = data.totals[key];
      return [key, Number.isSafeInteger(value) && value >= 0 ? value : 0];
    }),
  );
  return {
    format: 'channelvault-performance-v1',
    anonymized: anonymize,
    ...(!anonymize && { build, exportedAt: new Date().toISOString() }),
    retentionHours: Number.isSafeInteger(data.hours) ? data.hours : 24,
    totals,
  };
}

export function navigationSamples(entry: PerformanceNavigationTiming) {
  return [
    ['first_byte', entry.responseStart],
    ['page_load', entry.loadEventEnd],
  ].flatMap(([name, value]) =>
    typeof value === 'number' && value > 0 && value <= 300000
      ? [{ event: String(name), ms: Math.round(value) }]
      : [],
  );
}

export function playerTracker(send: (sample: Sample) => void) {
  const starts = new WeakMap<HTMLMediaElement, number>();
  const playing = new WeakSet<HTMLMediaElement>();
  return (type: string, element: HTMLMediaElement, now: number, others: HTMLMediaElement[]) => {
    if (type === 'play') starts.set(element, now);
    if (type === 'playing') {
      const start = starts.get(element);
      if (start !== undefined && now >= start && now - start <= 300000) {
        send({ event: 'startup', ms: Math.round(now - start) });
      }
      starts.delete(element);
      playing.add(element);
      if (
        others.some(
          other => other !== element && !other.paused && !other.muted && other.volume > 0,
        ) &&
        !element.muted &&
        element.volume > 0
      )
        send({ event: 'overlap' });
    }
    if (type === 'waiting' && playing.has(element) && !element.seeking) {
      playing.delete(element);
      send({ event: 'waiting' });
    }
    if (['pause', 'ended', 'emptied', 'error'].includes(type)) {
      playing.delete(element);
      starts.delete(element);
      if (type === 'error') send({ event: 'media_error' });
    }
  };
}

export function observe(enabled: Switches, send: (sample: Sample) => void, signal: AbortSignal) {
  if (enabled.browser) {
    window.addEventListener('error', () => send({ event: 'script_error' }), { signal });
  }
  if (!enabled.player) return;
  const timer = setInterval(() => {
    const media = document.querySelectorAll<HTMLMediaElement>('audio, video');
    if (Array.from(media).some(item => !item.paused && !item.ended && item.readyState >= 3)) {
      send({ event: 'playing' });
    }
  }, 10000);
  signal.addEventListener('abort', () => clearInterval(timer), { once: true });
  const track = playerTracker(send);
  const handle = (event: Event) => {
    if (!(event.target instanceof HTMLMediaElement)) return;
    const others =
      event.type === 'playing'
        ? Array.from(document.querySelectorAll<HTMLMediaElement>('audio, video'))
        : [];
    track(event.type, event.target, performance.now(), others);
  };
  for (const type of ['play', 'playing', 'waiting', 'pause', 'ended', 'emptied', 'error']) {
    document.addEventListener(type, handle, { capture: true, signal });
  }
}
