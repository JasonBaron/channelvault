import type { PlaylistType } from '../api/loader/loadPlaylistById';
import formatDate from '../functions/formatDates';

// A calendar date has no time zone. Preserve the day west of UTC.
function day(value?: string) {
  if (!value || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return;
  const date = new Date(value + 'T00:00:00Z');
  if (!Number.isFinite(date.getTime()) || !date.toISOString().startsWith(value)) return;
  return date.toLocaleDateString(navigator.language, { timeZone: 'UTC' });
}

export default function PlaylistDates({ playlist }: { playlist: PlaylistType }) {
  const published = day(playlist.playlist_published);
  const updated = day(playlist.playlist_updated);
  const first = day(playlist.first_saved_upload);
  const last = day(playlist.last_saved_upload);
  return (
    <>
      {published && (
        <p>
          {playlist.playlist_type === 'custom' ? 'Created' : 'Published'} · {published}
        </p>
      )}
      {updated && updated !== published && <p>Updated on YouTube · {updated}</p>}
      {!published && first && last && (
        <p title="Publication dates of videos saved in this playlist">
          {first === last
            ? 'Saved video published · ' + first
            : 'Saved video dates · ' + first + ' – ' + last}
        </p>
      )}
      {!published && !updated && !(first && last) && <p>Playlist date unavailable</p>}
      <p>Last refreshed: {formatDate(playlist.playlist_last_refresh)}</p>
    </>
  );
}
