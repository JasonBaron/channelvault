import APIClient from '../../functions/APIClient';

const deleteVideo = async (videoId: string, exclude = true) => {
  return APIClient(`/api/video/${videoId}/` + (exclude ? '' : '?allow_redownload=true'), {
    method: 'DELETE',
  });
};

export default deleteVideo;
