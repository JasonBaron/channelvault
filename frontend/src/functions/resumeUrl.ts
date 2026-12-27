import Routes from '../configuration/routes/RouteList';

export function resumeUrl(id: string, seconds: number, playlist?: string) {
  const params = new URLSearchParams({ t: String(Math.max(0, Number(seconds) || 0)) });
  if (playlist) params.set('playlist', playlist);
  return Routes.Video(id) + '?' + params;
}
