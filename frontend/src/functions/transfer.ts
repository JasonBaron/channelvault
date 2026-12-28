import type { NotificationType } from '../api/loader/loadNotifications';

export const phases = {
  prepare: ['Checking formats', 'Download the selected video and audio streams.'],
  transfer: ['Downloading', 'Finish the streams, then process the media file.'],
  processing: [
    'Stream received',
    'Download any remaining streams and prepare the file for indexing.',
  ],
  index: ['Indexing metadata', 'Move the file into your library.'],
  archive: ['Moving to library', 'Confirm the file was saved and remove it from the queue.'],
  saved: ['Saved to library', 'Continue with the queue or finish processing.'],
  comments: ['Checking comments', 'Finish any enabled metadata updates.'],
};

export function size(bytes: number) {
  const i = Math.max(0, Math.min(4, Math.floor(Math.log2(bytes || 1) / 10)));
  return (
    (bytes / 1024 ** i).toLocaleString(undefined, { maximumFractionDigits: 2 }) +
    ' ' +
    ['B', 'KiB', 'MiB', 'GiB', 'TiB'][i]
  );
}

export function duration(s: number) {
  return [Math.floor(s / 3600) || null, Math.floor(s / 60) % 60, s % 60]
    .filter(n => n !== null)
    .map(n => String(n).padStart(2, '0'))
    .join(':');
}

export function streamPercent(t: NotificationType['transfer']) {
  return t?.phase === 'transfer' && t.total && t.downloaded !== undefined
    ? Math.min(100, (100 * t.downloaded) / t.total)
    : undefined;
}
