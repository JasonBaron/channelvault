import { Fragment, useEffect, useEffectEvent, useState } from 'react';
import loadNotifications, {
  NotificationPages,
  NotificationResponseType,
} from '../api/loader/loadNotifications';
import LiveDownload from './LiveDownload';
import iconStop from '/img/icon-stop.svg';
import stopTaskByName from '../api/actions/stopTaskByName';
import { ApiResponseType } from '../functions/APIClient';

type NotificationsProps = {
  pageName: NotificationPages;
  includeReindex?: boolean;
  update?: boolean;
  requestId?: string;
  onActivity?: (videoId?: string, jobId?: string) => void;
  setShouldRefresh?: (isDone: boolean) => void;
};

const Notifications = ({
  pageName,
  includeReindex = false,
  update,
  requestId,
  onActivity,
  setShouldRefresh,
}: NotificationsProps) => {
  const [notificationResponse, setNotificationResponse] =
    useState<ApiResponseType<NotificationResponseType>>();

  const [stale, setStale] = useState(false);
  const { data: notificationResponseData } = notificationResponse ?? {};

  const onPoll = useEffectEvent((data: NotificationResponseType, wasActive: boolean) => {
    const current =
      data.find(n => n.transfer) ||
      data.find(n => n.id === requestId) ||
      data.find(n => n.group === 'download:run');
    onActivity?.(current?.transfer?.video_id, current?.id);
    if (pageName !== 'download' || wasActive !== Boolean(data.length)) {
      setShouldRefresh?.(!data.length);
    }
  });
  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    let wasActive = false;
    async function check() {
      let delay = 1000;
      try {
        const notifications = await loadNotifications(pageName, includeReindex);
        if (stopped) return;
        const data = notifications.data;
        if (!Array.isArray(data)) throw Error();
        setStale(false);
        setNotificationResponse(notifications);
        onPoll(data, wasActive);
        wasActive = data.length > 0;
        if (!wasActive) {
          if (pageName !== 'download') return;
          delay = requestId || update ? 1000 : 5000;
        }
      } catch {
        if (!stopped) setStale(true);
        delay = 5000;
      }
      if (!stopped) timer = setTimeout(check, delay);
    }
    timer = setTimeout(check, pageName === 'download' ? 0 : 1000);
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, [pageName, update, requestId, includeReindex]);

  return (
    <>
      {stale && <p role="status">Activity updates unavailable. Retrying in 5 seconds.</p>}
      {notificationResponseData?.map(notification =>
        notification.group === 'download:run' ? (
          <LiveDownload key={notification.id} notice={notification} />
        ) : (
          <div
            id={notification.id}
            className={`notification ${notification.level}`}
            key={notification.id}
          >
            <h3>{notification.title}</h3>
            <p>
              {notification.messages.map?.(message => {
                return (
                  <Fragment key={message}>
                    {message}
                    <br />
                  </Fragment>
                );
              }) || notification.messages}
            </p>
            <div className="task-control-icons">
              {notification['api_stop'] && notification.command !== 'STOP' && (
                <img
                  src={iconStop}
                  id="stop-icon"
                  title="Stop Task"
                  alt="stop icon"
                  onClick={async () => {
                    await stopTaskByName(notification.id);
                  }}
                />
              )}
            </div>
            <div
              className="notification-progress-bar"
              style={{ width: `${notification.progress * 100 || 0}%` }}
            ></div>
          </div>
        ),
      )}
    </>
  );
};

export default Notifications;
