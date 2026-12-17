import { useState } from 'react';
import { Link } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import type { Activity } from '../api/loader/loadActivity';
import type { BiggestChannelsStatsType } from '../api/loader/loadStatsBiggestChannels';
import type { VideoStatsType } from '../api/loader/loadStatsVideo';
import type { DownloadStatsType } from '../api/loader/loadStatsDownload';
import humanFileSize from '../functions/humanFileSize';
import VaultIcon from './VaultIcon';
import useIsAdmin from '../functions/useIsAdmin';

export function Storage({
  volume,
  video,
  si,
}: {
  volume?: Activity['volume'];
  video: VideoStatsType;
  si: boolean;
}) {
  const admin = useIsAdmin();
  const disk = volume && volume.total > 0 ? volume : null;
  const types = [video.type_videos, video.type_shorts, video.type_streams].map(
    t => t?.media_size ?? 0,
  );
  const values = disk ? [disk.used, disk.free] : types;
  const sum = disk ? disk.total : video.media_size;
  const names = disk ? ['Used', 'Free'] : ['Videos', 'Shorts', 'Streams'];
  if (disk && disk.total > disk.used + disk.free) {
    names.push('Reserved');
    values.push(disk.total - disk.used - disk.free);
  }
  const percent = (v: number) => (sum ? (100 * v) / sum : 0);
  const first = percent(values[0]),
    second = first + percent(values[1]);
  return (
    <section className="dash-card dash-storage">
      <h2>{disk ? 'Media volume' : 'Library storage'}</h2>
      <div
        className="dash-ring"
        style={{
          background: sum
            ? 'conic-gradient(var(--accent-font-dark) ' +
              first +
              '%, var(--dash-secondary) 0 ' +
              second +
              '%, var(--dash-track) 0)'
            : 'var(--dash-track)',
        }}
      >
        <div>
          <strong>{disk ? Math.round(first) + '%' : humanFileSize(sum, si)}</strong>
          <small>{disk ? 'of ' + humanFileSize(sum, si) + ' used' : 'indexed media'}</small>
        </div>
      </div>
      {values.map((value, i) => (
        <div key={i} className="dash-head dash-key">
          <span>
            <i />
            {names[i]}
          </span>
          <b>{humanFileSize(value, si)}</b>
        </div>
      ))}
      <small>
        {disk
          ? 'Includes all files on this volume.'
          : admin
            ? 'Volume capacity unavailable. Showing indexed media.'
            : 'By media type'}
      </small>
    </section>
  );
}

export function Ranking({
  lists,
  si,
}: {
  lists: (BiggestChannelsStatsType | undefined)[];
  si: boolean;
}) {
  const [sort, setSort] = useState(0);
  const list = lists[sort];
  const field = (['media_size', 'doc_count', 'duration'] as const)[sort];
  return (
    <section className="dash-card">
      <div className="dash-head">
        <h2>Top channels</h2>
        <select
          aria-label="Rank channels by"
          value={sort}
          onChange={e => setSort(Number(e.target.value))}
        >
          <option value="0">Media size</option>
          <option value="1">Videos</option>
          <option value="2">Duration</option>
        </select>
      </div>
      {!list ? (
        <p>Ranking unavailable.</p>
      ) : !list.length ? (
        <p>No channels yet.</p>
      ) : (
        list.map((c, i) => (
          <Link key={c.id} className="dash-rank" to={Routes.Channel(c.id)}>
            <span>{i + 1}</span>
            <span>
              {c.name}
              <i style={{ width: (100 * c[field]) / Math.max(1, list[0][field]) + '%' }} />
            </span>
            <b>
              {sort === 0
                ? humanFileSize(c.media_size, si)
                : sort === 1
                  ? c.doc_count.toLocaleString()
                  : c.duration_str}
            </b>
          </Link>
        ))
      )}
    </section>
  );
}

export function QueueSnapshot({
  activity,
  downloads,
}: {
  activity?: Activity;
  downloads?: DownloadStatsType;
}) {
  const admin = useIsAdmin();
  const window = activity?.window;
  return (
    <section className="dash-card dash-queue">
      <div className="dash-head">
        <h2>{window ? (window.open ? 'Current window' : 'Last window') : 'Download queue'}</h2>
        <VaultIcon name={window ? 'moon' : 'downloads'} />
      </div>
      {window && (
        <>
          <small>
            {window.start} to {window.end} · {activity?.zone}
          </small>
          <div className="dash-total">
            <strong>{window.count.toLocaleString()}</strong> still in the library
          </div>
        </>
      )}
      {admin && (
        <Link to={Routes.SettingsDashboard + '?report=history'}>
          View recorded results <VaultIcon name="next" />
        </Link>
      )}
      {downloads ? (
        <>
          <div className="dash-head dash-key">
            Pending now<b>{(downloads.pending ?? 0).toLocaleString()}</b>
          </div>
          {downloads.attention != null && (
            <div className="dash-head dash-key">
              Needs attention now<b>{downloads.attention.toLocaleString()}</b>
            </div>
          )}
        </>
      ) : (
        <p>Queue unavailable.</p>
      )}
      {admin && (
        <Link
          to={Routes.Downloads + '?ignored=false' + (downloads?.attention ? '&error=true' : '')}
        >
          {downloads?.attention ? 'Review errors' : 'Open queue'} <VaultIcon name="next" />
        </Link>
      )}
      {admin && (
        <Link to={Routes.SettingsScheduling}>
          Manage schedule <VaultIcon name="next" />
        </Link>
      )}
    </section>
  );
}
