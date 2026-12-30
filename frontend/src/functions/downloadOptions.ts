import type { AppSettingsConfigType } from '../api/loader/loadAppsettingsConfig';

export type Options = Pick<
  AppSettingsConfigType['downloads'],
  | 'format'
  | 'format_sort'
  | 'limit_speed'
  | 'limit_percent'
  | 'limit_reference_mbps'
  | 'throttledratelimit'
>;

export const audioOnly = 'ba[ext=m4a][acodec^=mp4a]';
const hd = 'bv[height<=1080]+ba/b[height<=1080]';
export const presets = [
  {
    name: 'Maximum quality',
    format: 'bv*+ba/b',
    hint: 'Choose the best available streams. Plex may need to transcode them.',
  },
  {
    name: 'Up to 1080p',
    format: hd,
    hint: 'Limit video height to 1080 pixels, including the fallback.',
  },
  {
    name: 'Compatibility',
    format:
      'bv[height<=1080][vcodec^=avc1]+ba[acodec^=mp4a]/b[height<=1080][vcodec^=avc1][acodec^=mp4a]/' +
      hd,
    hint: 'Prefer H.264 and AAC up to 1080p. If unavailable, other codecs up to 1080p can still download.',
  },
  {
    name: 'Audio only (AAC)',
    format: audioOnly,
    hint: 'Save the best available AAC audio without video. If no compatible track exists, the item needs attention. Re-downloading a video can replace it with audio.',
  },
  {
    name: 'Use yt-dlp defaults',
    format: null,
    hint: 'Let yt-dlp choose the format and sort order.',
  },
] as const;

export const channelPresets = [
  {
    name: 'Use application settings',
    format: null,
    hint: 'Follow the current application format, including future changes.',
  },
  ...presets.filter(p => p.format !== null),
];
export function channelChoice(saved: string | null) {
  return channelPresets.find(p => p.format === saved)?.name ?? 'Custom';
}

export function toMbps(kib: number) {
  return (kib * 8192) / 1_000_000;
}

// 0.001 Mbps is finer than the 0.008192 Mbps storage increment.
export function limitText(kib: number, unit: string) {
  return unit === 'Mbps' ? String(Number(toMbps(kib).toFixed(3))) : String(kib);
}

export function initialOptions(saved: Options) {
  const percent = saved.limit_percent;
  const relative = percent != null && saved.limit_reference_mbps != null;
  return {
    preset: presets.find(p => p.format === saved.format && !saved.format_sort)?.name ?? 'Custom',
    format: saved.format ?? '',
    sort: saved.format_sort ?? '',
    unit: relative ? '%' : 'Mbps',
    limit: relative
      ? String(percent)
      : saved.limit_speed === null
        ? ''
        : limitText(saved.limit_speed, 'Mbps'),
    reference: saved.limit_reference_mbps ?? null,
    fixed: saved.limit_speed,
    percent: percent?.toString() ?? '10',
    typed: false,
    threshold: saved.throttledratelimit?.toString() ?? '',
  };
}

// Keep a number typed before selecting % and retain the previous fixed
// limit if the user switches back before a measurement is available.
export function changeUnit(input: ReturnType<typeof initialOptions>, unit: string) {
  const cap = parseOptions(input).values.limit_speed;
  if (unit === '%') {
    const percent = input.typed && input.limit !== '' ? input.limit : input.percent;
    return { ...input, unit, limit: percent, percent, typed: false };
  }
  const fixed = input.unit === '%' ? (cap ?? input.fixed) : cap;
  return {
    ...input,
    unit,
    fixed,
    typed: false,
    percent: input.unit === '%' ? input.limit : input.percent,
    limit:
      fixed === null
        ? ''
        : Number.isSafeInteger(fixed) && fixed > 0
          ? limitText(fixed, unit)
          : input.limit,
  };
}

export function parseOptions(input: ReturnType<typeof initialOptions>) {
  const preset = presets.find(p => p.name === input.preset);
  const number = Number(input.limit);
  const relative = input.unit === '%';
  const cap = relative
    ? percentageLimit(input.reference ?? 0, input.limit)
    : input.limit === ''
      ? null
      : input.unit === 'Mbps'
        ? Math.round((number * 1_000_000) / 8192)
        : number;
  const threshold = input.threshold === '' ? null : Number(input.threshold);
  let error = '';
  if (relative && !validPercentage(input.limit)) {
    error = 'Enter 0.01 to 100 percent, with up to two decimal places.';
  } else if (relative && !input.reference) {
    error = 'Test server speed once to calculate this percentage.';
  } else if (relative && cap === null) {
    error = 'Increase the percentage to reach at least 1 KiB/s.';
  } else if (
    cap !== null &&
    (!/^(?:\d+|\d*\.\d+)$/.test(input.limit) || !Number.isSafeInteger(cap) || cap < 1)
  ) {
    error =
      'Enter a positive limit of at least 1 KiB/s. Use whole numbers in KiB/s, or leave blank for unlimited.';
  } else if (
    threshold !== null &&
    (!/^\d+$/.test(input.threshold) || !Number.isSafeInteger(threshold) || threshold < 1)
  ) {
    error = 'Enter a positive whole number in KiB/s or leave the threshold blank.';
  } else if (cap !== null && threshold !== null && threshold >= cap) {
    error = 'Keep the retry threshold below the speed limit to avoid repeated retries.';
  }
  const values: Options = {
    format: preset ? preset.format : input.format.trim() || null,
    format_sort: preset ? null : input.sort.trim() || null,
    limit_speed: cap,
    limit_percent: relative ? number : null,
    limit_reference_mbps: relative ? input.reference : null,
    throttledratelimit: threshold,
  };
  return { values, error, preset };
}

function validPercentage(value: string) {
  return /^\d+(\.\d{1,2})?$/.test(value) && Number(value) > 0 && Number(value) <= 100;
}

// The server reports Mbps to three places. Work in integer Kbps and
// hundredths of a percent to avoid losing one KiB/s at exact boundaries.
export function percentageLimit(mbps: number, percent: string) {
  if (!validPercentage(percent) || !Number.isFinite(mbps) || mbps <= 0 || mbps > 1_000_000)
    return null;
  const kib = Math.floor((Math.round(mbps * 1000) * Math.round(Number(percent) * 100)) / 81920);
  return kib >= 1 ? kib : null;
}

// A stored reference is still usable after reload, but only a recent
// successful test in this editor can temporarily replace the test button.
export function recentLimitLabel(saved: Options, values: Options, measured?: number) {
  if (
    !measured ||
    values.limit_reference_mbps !== measured ||
    values.limit_percent == null ||
    !values.limit_speed ||
    (saved.limit_speed === values.limit_speed &&
      saved.limit_percent === values.limit_percent &&
      saved.limit_reference_mbps === measured)
  )
    return null;

  if (
    saved.format !== values.format ||
    saved.format_sort !== values.format_sort ||
    saved.throttledratelimit !== values.throttledratelimit
  )
    return 'Save quality and speed';

  return 'Save ' + values.limit_percent + '% limit';
}
