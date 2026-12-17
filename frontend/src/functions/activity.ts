type Point = { date: string; count: number; media_size: number };

export const periods = [1, 7, 30, 60, 90] as const;
export function activitySeries(
  source: { hours: Point[]; days: Point[] },
  period: number,
  size: boolean,
  si: boolean,
) {
  const points = period === 1 ? source.hours : source.days.slice(-period);
  const divisor = si ? 1e9 : 1024 ** 3;
  const values = points.map(p => (size ? p.media_size / divisor : p.count));
  const maximum = Math.max(...values, 0);
  const step =
    size && maximum < 4
      ? Math.max(0.001, Math.ceil(maximum * 250) / 1000)
      : Math.max(1, Math.ceil(maximum / 4));
  const scale = step * 4;
  const path = values
    .map((v, i) => [(i * 600) / Math.max(1, values.length - 1), 160 - (v / scale) * 160].join(','))
    .join(' ');
  return {
    points,
    scale,
    path,
    total: points.reduce((sum, p) => sum + (size ? p.media_size : p.count), 0),
  };
}
