import type { Report } from '../api/loader/loadHistory';
import humanFileSize from './humanFileSize.ts';

export function reportTitle(window: Report['window'], period: number) {
  if (!window) {
    if (period === 0) return 'All recorded attempts';
    return period === 1 ? 'Last 24 hours' : 'Last ' + period + ' days';
  }
  return new Intl.DateTimeFormat(undefined, {
    timeZone: window.zone,
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  }).formatRange(new Date(window.start), new Date(window.end));
}

export function downloadSummary(data: Report, period: number, si: boolean, received: string) {
  const { attempts, saved, failed, unfinished, retries, media_size } = data.summary;
  return [
    'ChannelVault download history',
    reportTitle(data.window, period) + ' · ' + data.zone,
    'Snapshot taken ' + received,
    '',
    'Attempts: ' + attempts,
    'Saved: ' + saved,
    'Failed: ' + failed,
    'Unfinished: ' + unfinished,
    'Retries included in attempts: ' + retries,
    'Media saved: ' + humanFileSize(media_size, si),
    '',
    'Totals cover the entire selected period. An unfinished attempt has no recorded result yet.',
    '',
  ].join('\n');
}
