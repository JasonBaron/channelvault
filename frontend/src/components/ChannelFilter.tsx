import { useEffect, useId, useRef, useState } from 'react';
import APIClient from '../functions/APIClient';
import './PlaylistFilters.css';
import VaultIcon from './VaultIcon';

type Owner = { id: string; name: string };
type ChannelPage = { channels: Owner[]; after: string | null };
type Props = {
  source?: 'video' | 'playlist';
  revision?: number;
  selected: string[];
  change: (ids: string[]) => void;
};

async function loadOwners(source: 'video' | 'playlist', signal: AbortSignal) {
  const endpoint =
    source === 'video' ? '/api/video/filters/channels/' : '/api/playlist/filters/channels/';
  const owners = new Map<string, string>();
  let cursor = '';
  do {
    const suffix = cursor ? '?after=' + encodeURIComponent(cursor) : '';
    const response = await APIClient<ChannelPage>(endpoint + suffix, {
      signal,
    });
    const data = response.data;
    if (response.status !== 200 || !data?.channels || data.after === cursor) throw Error();
    for (const { id, name } of data.channels) owners.set(id, name);
    cursor = data.after ?? '';
  } while (cursor);
  return new Map(
    [...owners].sort((a, b) => a[1].localeCompare(b[1], undefined, { sensitivity: 'base' })),
  );
}

export default function ChannelFilter({ source = 'playlist', revision, selected, change }: Props) {
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useId();
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<string[]>([]);
  const [query, setQuery] = useState('');
  const [owners, setOwners] = useState<Map<string, string>>();
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    loadOwners(source, controller.signal)
      .then(result => {
        if (!controller.signal.aborted) {
          setOwners(result);
          setFailed(false);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [retry, revision, source]);

  useEffect(() => {
    if (!open) return;
    root.current?.querySelector('input')?.focus();
    function escape(event: KeyboardEvent) {
      if (event.key === 'Escape' && root.current?.contains(event.target as Node)) {
        event.preventDefault();
        close();
      }
    }
    function outside(event: PointerEvent) {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    }
    document.addEventListener('pointerdown', outside);
    document.addEventListener('keydown', escape);
    return () => {
      document.removeEventListener('pointerdown', outside);
      document.removeEventListener('keydown', escape);
    };
  }, [open]);

  const summary =
    selected.length === 0
      ? 'All channels'
      : selected.length === 1
        ? (owners?.get(selected[0]) ?? selected[0])
        : selected.length + ' channels';
  const options = new Map(owners);
  for (const id of selected) if (!options.has(id)) options.set(id, id);
  const names = new Set<string>();
  const duplicates = new Set<string>();
  const search = query.trim().toLocaleLowerCase();
  const visible = [...options].filter(([id, name]) => {
    if (names.has(name)) duplicates.add(name);
    names.add(name);
    return name.toLocaleLowerCase().includes(search) || id.toLowerCase().includes(search);
  });

  function close() {
    setOpen(false);
    trigger.current?.focus();
  }

  return (
    <div
      className="cv-playlist-channels"
      ref={root}
      onBlur={event => {
        if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget))
          setOpen(false);
      }}
    >
      <button
        type="button"
        className="cv-owner-toggle"
        ref={trigger}
        aria-expanded={open}
        aria-controls={open ? menu : undefined}
        aria-label={'Filter by channel · ' + summary}
        onClick={() => {
          setOpen(!open);
          setDraft(selected);
          setQuery('');
        }}
      >
        <VaultIcon name="channels" />
        <span>{summary}</span>
        <VaultIcon name="next" />
      </button>
      {open && (
        <div
          id={menu}
          className="cv-owner-menu"
          role="group"
          aria-label={source === 'video' ? 'Library channels' : 'Playlist channels'}
        >
          <input
            type="search"
            name="channel-search"
            aria-label="Search channels"
            placeholder="Search channels"
            value={query}
            onChange={e => setQuery(e.target.value)}
          />
          <button
            type="button"
            aria-pressed={!draft.length}
            onClick={() => {
              change([]);
              close();
            }}
          >
            All channels
          </button>
          <div className="cv-owner-list">
            {failed ? (
              <button
                type="button"
                onClick={() => {
                  setFailed(false);
                  setRetry(n => n + 1);
                }}
              >
                Could not load channels. Retry
              </button>
            ) : !owners ? (
              <span role="status">Loading channels…</span>
            ) : (
              !visible.length && <span role="status">No channels found</span>
            )}
            {visible.map(([id, name]) => (
              <label key={id}>
                <input
                  type="checkbox"
                  name={source + '-channel'}
                  value={id}
                  checked={draft.includes(id)}
                  onChange={e => {
                    const checked = e.target.checked;
                    setDraft(ids =>
                      checked ? [...ids, id] : ids.filter(current => current !== id),
                    );
                  }}
                />
                <span>
                  {name}
                  {duplicates.has(name) && <small>{id}</small>}
                </span>
              </label>
            ))}
          </div>
          <button
            type="button"
            className="cv-owner-done"
            onClick={() => {
              change(draft);
              close();
            }}
          >
            {draft.length ? 'Apply · ' + draft.length + ' selected' : 'Show all channels'}
          </button>
        </div>
      )}
    </div>
  );
}
