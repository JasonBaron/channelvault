import APIClient from '../../functions/APIClient';
import type { DownloadHistoryStatsType } from './loadStatsDownloadHistory';

export const outcomes = {
  attempts: 'Attempts',
  saved: 'Saved',
  failed: 'Failed',
  unfinished: 'Unfinished',
  retries: 'Retries',
};
export type Outcome = keyof typeof outcomes;
export type RecordedWindow = { id: number; start: string; end: string; zone: string };
type Attempt = {
  id: number;
  provider: string;
  media_id: string;
  title: string;
  channel: string;
  started: string;
  finished: string | null;
  media_size: number;
  outcome: 'saved' | 'failed' | 'unfinished';
  reason: string;
  retry: boolean;
};
export type Report = {
  zone: string;
  windows: RecordedWindow[];
  window: RecordedWindow | null;
  summary: Record<Outcome | 'media_size', number>;
  series: DownloadHistoryStatsType;
  page_size: number;
  items: Attempt[];
};

export default function loadHistory(
  window: number,
  period: number,
  outcome: Outcome,
  page: number,
  signal: AbortSignal,
) {
  const params = new URLSearchParams({
    window: String(window),
    period: String(period),
    outcome,
    page: String(page),
  });
  return APIClient<Report>('/api/stats/history/?' + params, { signal });
}
