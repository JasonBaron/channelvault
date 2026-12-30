// Only these named colors can be imported. No CSS text or external resources.
const colors = ['background', 'panel', 'text', 'accent', 'button', 'secondary'] as const;
export type Palette = Record<(typeof colors)[number], string> & {
  version: 1;
  name: string;
  scheme: 'light' | 'dark';
};

export const presets = new Map<string, Palette>([
  [
    'fjord.css',
    {
      version: 1,
      name: 'Fjord',
      scheme: 'dark',
      background: '#0B1821',
      panel: '#142A35',
      text: '#EBF6F7',
      accent: '#6EDBD1',
      button: '#116C71',
      secondary: '#F3BC80',
    },
  ],
  [
    'ember.css',
    {
      version: 1,
      name: 'Ember',
      scheme: 'dark',
      background: '#1D161A',
      panel: '#30232A',
      text: '#FFF4EB',
      accent: '#FFB47F',
      button: '#A13D35',
      secondary: '#D8A6E9',
    },
  ],
  [
    'linen.css',
    {
      version: 1,
      name: 'Linen',
      scheme: 'light',
      background: '#F3F0E6',
      panel: '#FFFEF8',
      text: '#243331',
      accent: '#226158',
      button: '#286559',
      secondary: '#9C4D2A',
    },
  ],
]);

export const maxPaletteBytes = 4096;

// Relative luminance of sRGB colors, used to check text and button contrast.
function luminance(hex: string) {
  const [r, g, b] = [1, 3, 5].map(i => {
    const c = Number.parseInt(hex.slice(i, i + 2), 16) / 255;
    return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function readable(a: string, b: string) {
  const x = luminance(a),
    y = luminance(b);
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05) >= 4.5;
}

export function parsePalette(text: string): Palette {
  if (new TextEncoder().encode(text).length > maxPaletteBytes)
    throw Error('Choose a JSON file up to 4 KiB.');
  let p;
  try {
    p = JSON.parse(text);
  } catch {
    throw Error('Invalid JSON. Start with the theme template.');
  }
  if (
    p?.version !== 1 ||
    !['dark', 'light'].includes(p.scheme) ||
    typeof p.name !== 'string' ||
    !/^[\p{L}\p{N} ._-]{1,32}$/u.test(p.name) ||
    !p.name.trim() ||
    Object.keys(p).length !== colors.length + 3
  )
    throw Error('Use the version 1 template with a theme name and a light or dark scheme.');
  if (!colors.every(key => typeof p[key] === 'string' && /^#[0-9a-f]{6}$/i.test(p[key])))
    throw Error('Use a six-digit hex color such as #116C71 for each color.');
  if (
    ![p.background, p.panel].every(bg =>
      [p.text, p.accent, p.secondary].every(fg => readable(bg, fg)),
    ) ||
    !readable(p.button, '#FFFFFF')
  )
    throw Error(
      'Increase contrast to at least 4.5 to 1 for text and accents on both backgrounds and white text on buttons.',
    );
  if (luminance(p.background) > luminance(p.text) !== (p.scheme === 'light'))
    throw Error('Choose a scheme that matches the background.');
  return { ...p, name: p.name.trim() };
}

export function variables(p: Palette) {
  return {
    '--main-bg': p.background,
    '--highlight-bg': p.panel,
    '--highlight-bg-transparent': p.panel + 'E6',
    '--main-font': p.text,
    '--accent-font-dark': p.accent,
    '--accent-font-light': 'color-mix(in srgb, ' + p.accent + ' 65%, ' + p.text + ')',
    '--button-bg': p.button,
    '--chart-secondary': p.secondary,
  };
}
