import { useId, useState } from 'react';
import type { Activity } from '../api/loader/loadActivity';
import { activitySeries } from '../functions/activity';
import humanFileSize from '../functions/humanFileSize';

export default function ActivityChart({
  data,
  period,
  si,
  history = false,
  windowEnd,
}: {
  data: Pick<Activity, 'zone' | 'hours' | 'days'>;
  history?: boolean;
  windowEnd?: string;
  period: number;
  si: boolean;
}) {
  const id = useId();
  const [size, setSize] = useState(false);
  const [cursor, setPosition] = useState<{ period: number; index: number }>();
  const setCursor = (index: number) => setPosition({ period, index });
  const { points, scale, path, total } = activitySeries(data, period, size, si);
  const hourly = period === 1;
  const short = new Intl.DateTimeFormat(
    undefined,
    hourly
      ? { timeZone: data.zone, hour: 'numeric', minute: '2-digit' }
      : { timeZone: 'UTC', month: 'short', day: 'numeric' },
  );
  const full = new Intl.DateTimeFormat(
    undefined,
    hourly
      ? {
          timeZone: data.zone,
          month: 'short',
          day: 'numeric',
          hour: 'numeric',
          minute: '2-digit',
          timeZoneName: 'short',
        }
      : { timeZone: 'UTC', month: 'short', day: 'numeric', year: 'numeric' },
  );
  const time = (index: number) =>
    hourly ? Number(points[index].date) : Date.parse(points[index].date + 'T00:00:00Z');
  const last = points.length - 1;
  const index = cursor?.period === period ? cursor.index : last;
  const point = points[index];
  const unit = si ? 'GB' : 'GiB';
  const label = (i: number) =>
    full.format(time(i)) +
    (hourly
      ? ' to ' +
        short.format(Math.min(time(i) + 3600000, windowEnd ? Date.parse(windowEnd) : Infinity))
      : '');
  const readout =
    point.count.toLocaleString() +
    ' ' +
    (point.count === 1 ? 'video' : 'videos') +
    ' · ' +
    humanFileSize(point.media_size, si);
  return (
    <section className="dash-card dash-chart">
      <div className="dash-head">
        <h2>{history ? 'Saved downloads by start time' : 'Downloads still in your library'}</h2>
        <div className="dash-switch">
          {['Videos', unit].map((name, i) => (
            <button
              key={name}
              type="button"
              aria-pressed={size === !!i}
              onClick={() => setSize(!!i)}
            >
              {name}
            </button>
          ))}
        </div>
      </div>
      <div className="dash-total">
        <strong>{size ? humanFileSize(total, si) : total.toLocaleString()}</strong>{' '}
        {history
          ? size
            ? 'saved'
            : total === 1
              ? 'download saved'
              : 'downloads saved'
          : size
            ? 'added'
            : total === 1
              ? 'video added'
              : 'videos added'}{' '}
        · {windowEnd ? 'recorded window' : hourly ? 'last 24 hours' : 'last ' + period + ' days'}
      </div>
      <div className="dash-graph">
        {[4, 3, 2, 1, 0].map(n => (
          <div className="dash-guide" key={n} style={{ top: (4 - n) * 25 + '%' }}>
            <span>{((n * scale) / 4).toLocaleString(undefined, { maximumFractionDigits: 3 })}</span>
          </div>
        ))}
        <svg viewBox="0 0 600 160" preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id={id} x2="0" y2="1">
              <stop stopColor="currentColor" stopOpacity=".37" />
              <stop offset="1" stopColor="currentColor" stopOpacity=".02" />
            </linearGradient>
          </defs>
          <polygon points={'0,160 ' + path + ' 600,160'} fill={'url(#' + id + ')'} />
          <polyline
            points={path}
            fill="none"
            stroke="currentColor"
            strokeWidth="2.5"
            vectorEffect="non-scaling-stroke"
            strokeLinejoin="round"
          />
        </svg>
        <div className="dash-pin" style={{ left: (index / last) * 100 + '%' }}>
          <i
            style={{
              bottom:
                (100 * (size ? point.media_size / (si ? 1e9 : 1024 ** 3) : point.count)) / scale +
                '%',
            }}
          />
        </div>
        <input
          type="range"
          min="0"
          max={last}
          value={index}
          aria-label={hourly ? 'Inspect hour' : 'Inspect day'}
          aria-valuetext={label(index) + ' ' + readout}
          onChange={e => setCursor(e.target.valueAsNumber)}
          onPointerMove={e => {
            if (e.pointerType === 'mouse') {
              const rect = e.currentTarget.getBoundingClientRect();
              setCursor(
                Math.max(
                  0,
                  Math.min(last, Math.round(((e.clientX - rect.left) * last) / rect.width)),
                ),
              );
            }
          }}
        />
        <div className="dash-ticks">
          {[0, 1, 2, 3].map(n => (
            <span key={n}>{short.format(time(Math.round((n * last) / 3)))}</span>
          ))}
        </div>
      </div>
      <div className="dash-head dash-readout">
        <span>{label(index)}</span>
        <b>{readout}</b>
      </div>
      <details>
        <summary>
          {hourly ? 'Hourly' : 'Daily'} breakdown · {data.zone}
        </summary>
        <div className="dash-scroll">
          <table>
            <thead>
              <tr>
                <th>{hourly ? 'Interval' : 'Date'}</th>
                <th>Videos</th>
                <th>Media size</th>
              </tr>
            </thead>
            <tbody>
              {points
                .map((p, i) => (
                  <tr key={p.date}>
                    <td>{label(i)}</td>
                    <td>{p.count.toLocaleString()}</td>
                    <td>{humanFileSize(p.media_size, si)}</td>
                  </tr>
                ))
                .reverse()}
            </tbody>
          </table>
        </div>
      </details>
    </section>
  );
}
