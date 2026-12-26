import APIClient from '../../functions/APIClient';

export type NotificationPages = 'download' | 'settings' | 'channel' | 'all';

export type NotificationType = {
  transfer?: {
    phase: 'prepare' | 'transfer' | 'processing' | 'index' | 'archive' | 'saved' | 'comments';
    video_id: string;
    title: string;
    channel: string;
    single: boolean;
    steps?: Record<string, number>;
    downloaded?: number;
    total?: number;
    estimated?: boolean;
    speed?: number;
    eta?: number;
  };
  title: string;
  group: string;
  api_stop: boolean;
  level: string;
  id: string;
  command: boolean | string;
  messages: string[];
  progress: number;
};

export type NotificationResponseType = NotificationType[];

const loadNotifications = async (pageName: NotificationPages, includeReindex = false) => {
  const searchParams = new URLSearchParams();

  if (!includeReindex && pageName !== 'all') {
    searchParams.append('filter', pageName);
  }

  const endpoint = `/api/notification/${searchParams.toString() ? `?${searchParams.toString()}` : ''}`;
  return APIClient<NotificationResponseType>(endpoint);
};

export default loadNotifications;
