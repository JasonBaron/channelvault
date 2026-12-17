import type { AppSettingsConfigType } from '../api/loader/loadAppsettingsConfig';

export type Options = Pick<
  AppSettingsConfigType['downloads'],
  'format' | 'format_sort' | 'limit_speed' | 'throttledratelimit'
>;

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
    name: 'Use yt-dlp defaults',
    format: null,
    hint: 'Let yt-dlp choose the format and sort order.',
  },
] as const;

export function toMbps(kib: number) {
  return (kib * 8192) / 1_000_000;
}

// 0.001 Mbps is finer than the 0.008192 Mbps storage increment.
export function limitText(kib: number, unit: string) {
  return unit === 'Mbps' ? String(Number(toMbps(kib).toFixed(3))) : String(kib);
}

export function initialOptions(saved: Options) {
  return {
    preset: presets.find(p => p.format === saved.format && !saved.format_sort)?.name ?? 'Custom',
    format: saved.format ?? '',
    sort: saved.format_sort ?? '',
    unit: 'Mbps',
    limit: saved.limit_speed === null ? '' : limitText(saved.limit_speed, 'Mbps'),
    threshold: saved.throttledratelimit?.toString() ?? '',
  };
}

export function parseOptions(input: ReturnType<typeof initialOptions>) {
  const preset = presets.find(p => p.name === input.preset);
  const number = Number(input.limit);
  const cap =
    input.limit === ''
      ? null
      : input.unit === 'Mbps'
        ? Math.round((number * 1_000_000) / 8192)
        : number;
  const threshold = input.threshold === '' ? null : Number(input.threshold);
  let error = '';
  if (cap !== null && (!/^\d*\.?\d+$/.test(input.limit) || !Number.isSafeInteger(cap) || cap < 1)) {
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
    throttledratelimit: threshold,
  };
  return { values, error, preset };
}

// yt-dlp accepts whole KiB/s. Round down so the requested share is a ceiling.
export function percentageLimit(mbps: number, percent: string) {
  const share = Number(percent);
  if (!/^\d+(\.\d+)?$/.test(percent) || share <= 0 || share > 100) return null;
  const kib = Math.floor((mbps * 1_000_000 * share) / (100 * 8192));
  return Number.isSafeInteger(kib) && kib >= 1 ? kib : null;
}
