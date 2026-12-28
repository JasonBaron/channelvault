import { useState } from 'react';
import { useOutletContext } from 'react-router-dom';
import updateUserConfig from '../api/actions/updateUserConfig';
import { useUserConfigStore } from '../stores/UserConfigStore';
import type { OutletContextType } from '../pages/Base';
import VaultIcon from './VaultIcon';

const libraryViews = ['cinema', 'grid', 'list', 'table'] as const;
const queueViews = ['grid', 'list'] as const;

export default function LayoutPicker({
  queue = false,
  playlist = false,
}: {
  queue?: boolean;
  playlist?: boolean;
}) {
  const { cinema, setCinema } = useOutletContext<OutletContextType>();
  const { userConfig, setUserConfig } = useUserConfigStore();
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(false);
  const library = !queue && !playlist;
  const field = playlist
    ? 'view_style_playlist'
    : queue
      ? 'view_style_downloads'
      : 'view_style_home';
  const current = userConfig[field];
  const selected = library && current === 'grid' && cinema ? 'cinema' : current;

  async function choose(view: (typeof libraryViews)[number]) {
    if (pending || view === selected) return;
    setPending(true);
    setError(false);
    try {
      // Other screens and older clients only understand the existing grid style.
      const next = view === 'cinema' ? 'grid' : view;
      if (current !== next) {
        const result = await updateUserConfig({ [field]: next });
        if (result.status !== 200 || result.data?.[field] !== next) throw new Error();
        setUserConfig(result.data);
      }
      if (library) setCinema(view === 'cinema');
    } catch {
      setError(true);
    } finally {
      setPending(false);
    }
  }

  return (
    <div>
      <div
        className="cv-modes"
        role="group"
        aria-label={playlist ? 'Playlists layout' : queue ? 'Downloads layout' : 'Library layout'}
        aria-busy={pending}
      >
        {(library ? libraryViews : queueViews).map(view => {
          const name = view.charAt(0).toUpperCase() + view.slice(1);
          return (
            <button
              type="button"
              disabled={pending}
              aria-label={name + ' view'}
              title={name + ' view'}
              aria-pressed={view === selected}
              key={view}
              onClick={() => choose(view)}
            >
              <VaultIcon name={view} />
              <span>{name}</span>
            </button>
          );
        })}
      </div>
      {error && <p role="alert">Could not save the layout. Try again.</p>}
    </div>
  );
}
