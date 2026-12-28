import APIClient from '../../functions/APIClient';

const restoreSnapshot = async (snapshotId: string) => {
  return APIClient<{ accepted: boolean }>(`/api/appsettings/snapshot/${snapshotId}/`, {
    method: 'POST',
  });
};

export default restoreSnapshot;
