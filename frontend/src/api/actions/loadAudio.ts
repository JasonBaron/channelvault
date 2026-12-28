import getApiUrl from '../../configuration/getApiUrl';
import getFetchCredentials from '../../configuration/getFetchCredentials';
import getCookie from '../../functions/getCookie';

export async function loadAudio(id: string, signal?: AbortSignal) {
  const token = getCookie('csrftoken');
  const response = await fetch(getApiUrl() + '/api/video/' + encodeURIComponent(id) + '/audio/', {
    method: 'POST',
    signal,
    credentials: getFetchCredentials(),
    headers: token ? { 'X-CSRFToken': token } : {},
  });
  const type = response.headers.get('Content-Type')?.split(';')[0];
  const extension = type === 'audio/ogg' ? 'opus' : type === 'audio/mp4' ? 'm4a' : null;
  if (!response.ok || !extension) {
    const details = type === 'application/json' ? await response.json() : null;

    throw new Error(
      typeof details?.error === 'string'
        ? details.error
        : 'Could not prepare audio. Check your session and retry.',
    );
  }
  const data = await response.blob();
  if (!data.size) throw new Error('The audio track is empty.');
  return { data, extension };
}
