import { HelpLink } from '../components/HelpLink';
import { loadFailed } from '../stores/RequestNotice';
import { ExperimentalActions } from '../components/Experiments';
import { useEffect, useState } from 'react';
import loadBackupList, { BackupListType } from '../api/loader/loadBackupList';
import SettingsNavigation from '../components/SettingsNavigation';
import updateTaskByName from '../api/actions/updateTaskByName';
import queueBackup from '../api/actions/queueBackup';
import restoreBackup from '../api/actions/restoreBackup';
import Notifications from '../components/Notifications';
import Button from '../components/Button';
import { ApiResponseType } from '../functions/APIClient';
import ToggleConfig from '../components/ToggleConfig';
import queueStartFilesystemRescan, {
  previewFilesystemRescan,
} from '../api/actions/queueStartFilesystemRescan';
import queueManualImport from '../api/actions/queueManualImport';

const SettingsActions = () => {
  const [deleteIgnored, setDeleteIgnored] = useState(false);
  const [deletePending, setDeletePending] = useState(false);
  const [processingImports, setProcessingImports] = useState(false);
  const [reSyncMeta, setReSyncMeta] = useState(false);
  const [backupStarted, setBackupStarted] = useState(false);
  const [isRestoringBackup, setIsRestoringBackup] = useState(false);
  const [reScanningFileSystem, setReScanningFileSystem] = useState(false);
  const [rescanIgnoreErrors, setRescanIgnoreErrors] = useState(false);
  const [rescanPreferLocal, setRescanPreferLocal] = useState(false);
  const [manualPreferLocal, setManualPreferLocal] = useState(false);
  const [manualIgnoreErrors, setManualIgnoreErrors] = useState(false);

  const [backupListResponse, setBackupListResponse] = useState<ApiResponseType<BackupListType>>();

  const { data: backupListResponseData } = backupListResponse ?? {};

  const backups = backupListResponseData;
  const hasBackups = !!backups && backups?.length > 0;

  useEffect(() => {
    (async () => {
      const backupListResponse = await loadBackupList();

      setBackupListResponse(backupListResponse);
    })().catch(loadFailed);
  }, []);

  return (
    <>
      <title>ChannelVault | Actions</title>
      <div className="boxed-content">
        <SettingsNavigation />
        <Notifications
          pageName={'all'}
          update={
            deleteIgnored ||
            deletePending ||
            processingImports ||
            reSyncMeta ||
            backupStarted ||
            isRestoringBackup ||
            reScanningFileSystem
          }
          setShouldRefresh={() => {
            setDeleteIgnored(false);
            setDeletePending(false);
            setProcessingImports(false);
            setReSyncMeta(false);
            setBackupStarted(false);
            setIsRestoringBackup(false);
            setReScanningFileSystem(false);
          }}
        />

        <div className="title-bar">
          <h1>Actions</h1>
        </div>
        <ExperimentalActions />
        <div className="settings-group">
          <h2>Import media files</h2>
          <HelpLink topic="actions" section="import-media-files">
            Prepare files for import
          </HelpLink>
          <p>
            Put a copy of each MP4, MKV or WebM file in the <code>import</code> folder under your
            cache directory. End the filename with the YouTube ID, for example{' '}
            <code>My video [abcdefghijk].mp4</code>, or include matching metadata JSON. ChannelVault
            moves imported files into the library and may convert them to MP4.
          </p>
          <div id="manual-import">
            <div className="settings-box-wrapper">
              <div>
                <p>Prefer embedded metadata</p>
              </div>
              <ToggleConfig
                name="manual_prefer_local"
                value={manualPreferLocal}
                updateCallback={() => setManualPreferLocal(!manualPreferLocal)}
              />
            </div>
            <div className="settings-box-wrapper">
              <div>
                <p>Ignore missing metadata errors</p>
              </div>
              <ToggleConfig
                name="manual_ignore_error"
                value={manualIgnoreErrors}
                updateCallback={() => setManualIgnoreErrors(!manualIgnoreErrors)}
              />
            </div>
            {processingImports && <p>Processing import</p>}
            {!processingImports && (
              <Button
                label="Start import"
                onClick={async () => {
                  await queueManualImport(manualIgnoreErrors, manualPreferLocal);
                  setProcessingImports(true);
                }}
              />
            )}
          </div>
        </div>
        <div className="settings-group">
          <h2>Embed metadata into media file</h2>
          <HelpLink topic="actions" section="embed-metadata-into-media-files">
            What embedding changes
          </HelpLink>
          <p>Embed metadata into media files as mp4 tags.</p>
          <div id="re-meta">
            {reSyncMeta && <p>Processing video metadata</p>}
            {!reSyncMeta && (
              <Button
                label="Start process"
                onClick={async () => {
                  await updateTaskByName('resync_metadata');
                  setReSyncMeta(true);
                }}
              />
            )}
          </div>
        </div>
        <div className="settings-group">
          <h2>ZIP file index backup</h2>
          <HelpLink topic="actions" section="zip-file-index-backup-and-restore">
            What the backup includes
          </HelpLink>
          <p>
            Export your database to a zip file stored at{' '}
            <span className="settings-current">cache/backup</span>.
          </p>
          <p>
            <i>
              Zip file backups are very slow for large archives and consistency is not guaranteed,
              use snapshots instead. Make sure no other tasks are running when creating a Zip file
              backup.
            </i>
          </p>
          <div id="db-backup">
            {backupStarted && <p>Backing up archive</p>}
            {!backupStarted && (
              <Button
                label="Start backup"
                onClick={async () => {
                  await queueBackup();
                  setBackupStarted(true);
                }}
              />
            )}
          </div>
        </div>
        <div className="settings-group">
          <h2>Restore from backup</h2>
          <HelpLink topic="actions" section="zip-file-index-backup-and-restore">
            Before you restore
          </HelpLink>
          <p>
            <span className="danger-zone">Danger Zone</span>: Each index present in the backup will
            replace its current contents.
          </p>
          <p>
            Restore from available backup files from{' '}
            <span className="settings-current">cache/backup</span>.
          </p>
          {!hasBackups && <p>No backups found.</p>}
          {hasBackups && (
            <>
              <div className="backup-grid-row">
                <span></span>
                <span>Timestamp</span>
                <span>Source</span>
                <span>Filename</span>
              </div>
              {isRestoringBackup && <p>Restore queued. Check Jobs for the result.</p>}
              {!isRestoringBackup &&
                backups.map(backup => {
                  return (
                    <div key={backup.filename} id={backup.filename} className="backup-grid-row">
                      <Button
                        label="Restore"
                        onClick={async () => {
                          if (
                            !window.confirm(
                              `Replace the catalog indexes saved in ${backup.filename}? Later changes to those indexes will no longer be visible. Stop other jobs first.`,
                            )
                          )
                            return;
                          try {
                            const result = await restoreBackup(backup.filename);
                            if (!result.data?.task_id) throw new Error();
                            setIsRestoringBackup(true);
                          } catch {
                            window.alert(
                              'Could not confirm the restore request. Check Jobs before retrying.',
                            );
                          }
                        }}
                      />
                      <span>{backup.timestamp}</span>
                      <span>{backup.reason}</span>
                      <span>{backup.filename}</span>
                    </div>
                  );
                })}
            </>
          )}
        </div>
        <div className="settings-group">
          <h2>Rescan filesystem</h2>
          <HelpLink topic="actions" section="rescan-filesystem">
            Preview a rescan
          </HelpLink>
          <p>
            Preview new and missing videos before importing. Missing files stay in the catalog.
            Check your storage mounts if the counts look unexpected.
          </p>
          <div id="fs-rescan">
            <div className="settings-box-wrapper">
              <div>
                <p>Prefer embedded metadata</p>
              </div>
              <ToggleConfig
                name="prefer_local"
                value={rescanPreferLocal}
                updateCallback={() => setRescanPreferLocal(!rescanPreferLocal)}
              />
            </div>
            <div className="settings-box-wrapper">
              <div>
                <p>Ignore missing metadata errors</p>
              </div>
              <ToggleConfig
                name="ignore_error"
                value={rescanIgnoreErrors}
                updateCallback={() => setRescanIgnoreErrors(!rescanIgnoreErrors)}
              />
            </div>
            {reScanningFileSystem && <p>Scan queued. Check Jobs for the result.</p>}
            {!reScanningFileSystem && (
              <Button
                label="Rescan filesystem"
                onClick={async () => {
                  try {
                    const { data } = await previewFilesystemRescan();
                    if (!data) throw new Error();
                    if (
                      !window.confirm(
                        `Found ${data.new} new videos and ${data.missing} missing entries. Rescan and import new videos? Missing entries will be kept.`,
                      )
                    )
                      return;
                    const result = await queueStartFilesystemRescan(
                      rescanIgnoreErrors,
                      rescanPreferLocal,
                    );
                    if (!result.data?.task_id) throw new Error();
                    setReScanningFileSystem(true);
                  } catch {
                    window.alert(
                      'Could not confirm the scan. Check your storage and Jobs before retrying.',
                    );
                  }
                }}
              />
            )}
          </div>
        </div>
      </div>
    </>
  );
};

export default SettingsActions;
