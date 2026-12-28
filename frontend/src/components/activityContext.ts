import { createContext } from 'react';
import type { NotificationResponseType } from '../api/loader/loadNotifications';

export const ActivityContext = createContext<{
  notices?: NotificationResponseType;
  stale: boolean;
  refresh: () => void;
  open: () => void;
  close: () => void;
  dialog: React.RefObject<HTMLDialogElement | null>;
}>({ stale: false, refresh: () => {}, open: () => {}, close: () => {}, dialog: { current: null } });
