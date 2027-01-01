import { HelpLink } from '../components/HelpLink';
import { loadFailed } from '../stores/RequestNotice';
import SubscriptionSchedule from '../components/SubscriptionSchedule';
import '../components/DownloadSchedule.css';
import DownloadSchedule from '../components/DownloadSchedule';

import SettingsNavigation from '../components/SettingsNavigation';
import Button from '../components/Button';
import PaginationDummy from '../components/PaginationDummy';
import { Fragment, useEffect, useState } from 'react';
import loadSchedule, { ScheduleResponseType } from '../api/loader/loadSchedule';
import loadAppriseNotification, {
  AppriseNotificationType,
} from '../api/loader/loadAppriseNotification';
import createAppriseNotificationUrl, {
  AppriseTaskNameType,
} from '../api/actions/createAppriseNotificationUrl';
import testAppriseNotificationUrl, {
  TestNotificationResponseType,
} from '../api/actions/testAppriseNotificationUrl';
import deleteAppriseNotificationUrl from '../api/actions/deleteAppriseNotificationUrl';
import { ApiError, ApiResponseType } from '../functions/APIClient';

const getGroupedSchedule = (
  scheduleResponse: ApiResponseType<ScheduleResponseType> | undefined,
) => {
  const { data: scheduleResponseData } = scheduleResponse ?? {};

  const groupedSchedules = Object.groupBy(scheduleResponseData || [], ({ name }) => name);

  const { update_subscribed, download_pending, run_backup, check_reindex, thumbnail_check } =
    groupedSchedules;

  const updateSubscribedSchedule = update_subscribed?.pop();
  const downloadPendingSchedule = download_pending?.pop();
  const runBackup = run_backup?.pop();
  const checkReindexSchedule = check_reindex?.pop();
  const thumbnailCheckSchedule = thumbnail_check?.pop();

  return {
    updateSubscribedSchedule,
    downloadPendingSchedule,
    runBackup,
    checkReindexSchedule,
    thumbnailCheckSchedule,
  };
};

const SettingsScheduling = () => {
  const [refresh, setRefresh] = useState(false);

  const [scheduleResponse, setScheduleResponse] = useState<ApiResponseType<ScheduleResponseType>>();
  const [appriseNotification, setAppriseNotification] =
    useState<ApiResponseType<AppriseNotificationType>>();

  const [notificationUrl, setNotificationUrl] = useState<string | undefined>();
  const [notificationTask, setNotificationTask] = useState<AppriseTaskNameType | string>('');
  const [testNotificationMessage, setTestNotificationMessage] = useState<{
    message: string;
    success: boolean;
  } | null>(null);

  const { data: appriseNotificationData } = appriseNotification ?? {};

  useEffect(() => {
    (async () => {
      if (refresh) {
        const scheduleResponse = await loadSchedule();
        const appriseNotificationResponse = await loadAppriseNotification();

        setScheduleResponse(scheduleResponse);
        setAppriseNotification(appriseNotificationResponse);

        setRefresh(false);
      }
    })().catch(loadFailed);
  }, [refresh]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setRefresh(true);
  }, []);

  const {
    checkReindexSchedule,
    downloadPendingSchedule,
    runBackup,
    thumbnailCheckSchedule,
    updateSubscribedSchedule,
  } = getGroupedSchedule(scheduleResponse);

  return (
    <>
      <title>ChannelVault | Scheduling Settings</title>
      <div className="boxed-content">
        <SettingsNavigation />

        <div className="title-bar">
          <h1>Scheduling</h1>
        </div>
        {scheduleResponse?.data && (
          <DownloadSchedule
            key={JSON.stringify([
              downloadPendingSchedule?.schedule,
              downloadPendingSchedule?.config.window,
            ])}
            current={downloadPendingSchedule}
            refresh={() => setRefresh(true)}
          />
        )}

        {scheduleResponse && !scheduleResponse.data && (
          <p role="alert">Couldn’t load your download schedule. Refresh before editing.</p>
        )}
        {scheduleResponse?.data && (
          <section className="cv-schedules">
            <h2>Background tasks</h2>
            <HelpLink topic="scheduling" section="background-tasks">
              Task schedule help
            </HelpLink>
            <p>Open a task to change when it runs. Times use the server’s time zone.</p>
            <SubscriptionSchedule
              key={'uploads' + JSON.stringify(updateSubscribedSchedule)}
              task="update_subscribed"
              current={updateSubscribedSchedule}
              refresh={() => setRefresh(true)}
            />
            <SubscriptionSchedule
              key={'metadata' + JSON.stringify(checkReindexSchedule)}
              task="check_reindex"
              current={checkReindexSchedule}
              refresh={() => setRefresh(true)}
            />
            <SubscriptionSchedule
              key={'artwork' + JSON.stringify(thumbnailCheckSchedule)}
              task="thumbnail_check"
              current={thumbnailCheckSchedule}
              refresh={() => setRefresh(true)}
            />
            <SubscriptionSchedule
              key={'backup' + JSON.stringify(runBackup)}
              task="run_backup"
              current={runBackup}
              refresh={() => setRefresh(true)}
            />
          </section>
        )}
        <div className="settings-group">
          <h2>Add Notification URL</h2>
          <HelpLink topic="scheduling" section="notifications">
            Notification help
          </HelpLink>
          <div className="settings-item">
            {!appriseNotificationData && <p>No notifications stored</p>}
            {appriseNotificationData && (
              <>
                <div className="description-text">
                  {Object.entries(appriseNotificationData)?.map(([key, { urls, title }]) => {
                    return (
                      <Fragment key={key}>
                        <h3>{title}</h3>

                        {urls.map((url: string) => {
                          return (
                            <p key={`${key}_${url}`}>
                              <span>{url} </span>
                              <Button
                                type="button"
                                className="danger-button"
                                label="Delete"
                                onClick={async () => {
                                  await deleteAppriseNotificationUrl(
                                    key as AppriseTaskNameType,
                                    url,
                                  );

                                  setRefresh(true);
                                }}
                              />
                            </p>
                          );
                        })}
                      </Fragment>
                    );
                  })}
                </div>
              </>
            )}
          </div>

          <div className="settings-item">
            <div>
              <p>
                <i>
                  Send notification on completed tasks with the help of the{' '}
                  <a href="https://github.com/caronc/apprise" target="_blank">
                    Apprise
                  </a>{' '}
                  library.
                </i>
              </p>

              <select
                value={notificationTask}
                onChange={e => {
                  setNotificationTask(e.currentTarget.value);
                }}
              >
                <option value="">-- select task --</option>
                <option value="update_subscribed">Rescan your Subscriptions</option>
                <option value="extract_download">Add to download queue</option>
                <option value="download_pending">Downloading</option>
                <option value="check_reindex">Reindex Documents</option>
              </select>

              <input
                type="password"
                name="apprise-url"
                autoComplete="off"
                placeholder="Apprise notification URL"
                value={notificationUrl}
                onChange={e => {
                  setNotificationUrl(e.currentTarget.value);
                }}
              />

              <div className="button-box">
                <Button
                  label="Save"
                  disabled={!notificationUrl || !notificationTask}
                  onClick={async () => {
                    await createAppriseNotificationUrl(
                      notificationTask as AppriseTaskNameType,
                      notificationUrl || '',
                    );
                    setNotificationUrl('');
                    setRefresh(true);
                  }}
                />

                <Button
                  label="Test"
                  disabled={!notificationUrl || !notificationTask}
                  onClick={async () => {
                    setTestNotificationMessage(null);
                    try {
                      const response: ApiResponseType<TestNotificationResponseType> =
                        await testAppriseNotificationUrl(
                          notificationTask as AppriseTaskNameType,
                          notificationUrl || '',
                        );
                      if (response.data?.success) {
                        setTestNotificationMessage({
                          message: response.data.message,
                          success: true,
                        });
                      } else {
                        setTestNotificationMessage({
                          message: response.data?.message || 'Test notification failed',
                          success: true,
                        });
                      }
                    } catch (error) {
                      const apiError = error as ApiError;
                      if (apiError.status && apiError.message) {
                        setTestNotificationMessage({ message: apiError.message, success: false });
                      } else {
                        setTestNotificationMessage({
                          message: 'An unexpected error occurred while testing notification.',
                          success: false,
                        });
                      }
                    }
                    setRefresh(true);
                  }}
                />
              </div>
              {testNotificationMessage && (
                <div
                  className={!testNotificationMessage.success ? 'danger-zone' : ''}
                  style={{ margin: '10px 5px' }}
                >
                  <p>{testNotificationMessage.message}</p>
                </div>
              )}
            </div>
          </div>
        </div>

        <PaginationDummy />
      </div>
    </>
  );
};

export default SettingsScheduling;
