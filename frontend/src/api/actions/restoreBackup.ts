import APIClient from '../../functions/APIClient';

const restoreBackup = async (fileName: string) => {
  return APIClient<{ task_id: string }>(`/api/appsettings/backup/${fileName}/`, {
    method: 'POST',
  });
};

export default restoreBackup;
