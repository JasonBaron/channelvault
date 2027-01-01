// Small stroke icons share the current theme and need no network requests.
const paths = {
  trash: 'M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7',
  addToList: 'M3 5h15M3 11h9M3 17h7M18 12v9m-4.5-4.5h9',
  audio: 'M3 10v4m4-8v12m5-15v18m5-15v12m4-8v4',
  thumb: 'M7 10v11H3V10zM7 10l5-7q3-1 3 2l-1 5h5q3 0 2 3l-2 6q-.5 2-3 2H7',
  external: 'M14 3h7v7m0-7L10 14M9 5H4v15h15v-5',
  help: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4.5 2.6Q12 12.5 12 14m0 3h.01',
  activity: 'M2 12h5l3-8 4 16 3-8h5',
  library: 'M4 4v16M9 4v16M14 5l5 15',
  channels:
    'M6 5a10 10 0 0 0 0 14M18 5a10 10 0 0 1 0 14M9 8a6 6 0 0 0 0 8M15 8a6 6 0 0 1 0 8M12 11v2',
  playlists: 'M3 5h17M3 11h8M3 17h6M14 11l7 4.5-7 4.5z',
  downloads: 'M12 3v12m-5-5 5 5 5-5M3 16v4h18v-4',
  processing: 'M5 5h14v14H5zM9 9h6v6H9zM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3M19 9h3m-3 6h3',
  schedule: 'M4 6h16v14H4zM8 3v5m8-5v5M4 10h16M9 15l2 2 4-4',
  settings:
    'M3 7h3m6 0h9M3 17h9m6 0h3M6 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0M12 17a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  logout: 'M10 4H4v16h6M9 12h12m-5-5 5 5-5 5',
  menu: 'M3 5h18M3 12h18M3 19h18',
  close: 'M5 5l14 14M19 5 5 19',
  panel: 'M3 4h18v16H3zM9 4v16',
  search: 'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0m-2 5 6 6',
  cinema: 'M2 4h20v16H2zM2 9h20M9 9v11',
  grid: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  list: 'M3 5h1m4 0h13M3 12h1m4 0h13M3 19h1m4 0h13',
  table: 'M2 4h20v16H2zM2 9h20M2 14h20M10 9v11',
  play: 'M6 3l14 9-14 9z',
  next: 'M9 5l7 7-7 7',
  prev: 'M15 5l-7 7 7 7',
  history: 'M3 4v6h6M3 10a9 9 0 1 1 1 7M12 7v5l3 2',
  plus: 'M4 12h16M12 4v16',
  refresh: 'M3 4v6h6M3 10a9 9 0 0 1 16-4M21 20v-6h-6m6 0a9 9 0 0 1-16 4',
  moon: 'M21 14A9 9 0 0 1 10 3a9 9 0 1 0 11 11Z',
};
export type VaultIconName = keyof typeof paths;
export default function VaultIcon({ name }: { name: VaultIconName }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={paths[name]} />
    </svg>
  );
}
