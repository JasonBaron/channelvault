import APIClient from '../../functions/APIClient';
import type { DownloadHistoryStatsType } from './loadStatsDownloadHistory';

export type Activity = {
  zone: string;
  hours: DownloadHistoryStatsType;
  days: DownloadHistoryStatsType;
  window: { start: string; end: string; open: boolean; count: number } | null;
  volume: { total: number; used: number; free: number } | null;
};

export default function loadActivity() {
  return APIClient<Activity>('/api/stats/activity/');
}
