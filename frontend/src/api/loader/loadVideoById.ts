import APIClient from '../../functions/APIClient';
import { VideoType } from '../../pages/Home';

export type Rating = 'like' | 'dislike' | 'none';
export type VideoResponseType = VideoType & { my_rating?: Rating };

const loadVideoById = async (youtubeId: string) => {
  return APIClient<VideoResponseType>(`/api/video/${youtubeId}/`);
};

export default loadVideoById;
