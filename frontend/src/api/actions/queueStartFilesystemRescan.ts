import APIClient from '../../functions/APIClient';

export const previewFilesystemRescan = () =>
  APIClient<{ new: number; missing: number }>('/api/appsettings/rescan-filesystem/', {
    cache: 'no-store',
  });

const queueStartFilesystemRescan = async (ignore_error: boolean, prefer_local: boolean) => {
  return APIClient<{ task_id: string }>('/api/appsettings/rescan-filesystem/', {
    method: 'POST',
    body: { ignore_error, prefer_local },
  });
};
export default queueStartFilesystemRescan;
