import { useSearchParams } from 'react-router-dom';
import { useEffect, useState } from 'react';
import loadSearch, { SearchResultsType } from '../api/loader/loadSearch';
import VideoList from '../components/VideoList';
import ChannelList from '../components/ChannelList';
import PlaylistList from '../components/PlaylistList';
import SubtitleList from '../components/SubtitleList';
import EmbeddableVideoPlayer from '../components/EmbeddableVideoPlayer';
import SearchExampleQueries from '../components/SearchExampleQueries';
import Filterbar from '../components/Filterbar';
import { useUserConfigStore } from '../stores/UserConfigStore';
import './LibraryTools.css';

const scopes = {
  simple: 'All',
  video: 'Videos',
  channel: 'Channels',
  playlist: 'Playlists',
  full: 'Spoken words',
};
type Scope = keyof typeof scopes;
type ResponseState = { key: string; data?: SearchResultsType; failed?: boolean };

// Each index can finish independently. Never display a previous query's selection.
function useResults(query: string, params: string, revision: number, videoId: string | null) {
  const key = JSON.stringify([query, params, revision, videoId]);
  const [response, setResponse] = useState<ResponseState>();
  useEffect(() => {
    if (!query) return;
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const result = await loadSearch(
          query,
          Object.fromEntries(new URLSearchParams(params)),
          controller.signal,
        );
        if (!controller.signal.aborted)
          setResponse({
            key,
            data: result.data,
            failed: result.status !== 200 || !result.data?.results,
          });
      } catch {
        if (!controller.signal.aborted) setResponse({ key, failed: true });
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, params, key]);
  return !query ? { key } : response?.key === key ? response : undefined;
}

const Search = () => {
  const { userConfig: config } = useUserConfigStore();
  const [params, setParams] = useSearchParams();
  const videoId = params.get('videoId');
  const [term, setTerm] = useState(params.get('q') ?? '');
  const [scope, setScope] = useState<Scope>('simple');
  const [exact, setExact] = useState(false);
  const [creator, setCreator] = useState('');
  const [duration, setDuration] = useState('');
  const [order, setOrder] = useState('');
  const [expanded, setExpanded] = useState(false);
  const [deletion, setDeletion] = useState('');
  const [allVideos, setAllVideos] = useState(false);
  const [revision, setRevision] = useState(0);
  const refresh = (changed: boolean) => {
    if (changed) setRevision(n => n + 1);
  };
  const q = term.trim();
  const prefix = q.match(/^(simple|video|channel|playlist|full):/i)?.[1]?.toLowerCase() as
    | Scope
    | undefined;
  const kind = prefix ?? scope;
  const showChannel = kind === 'video' || kind === 'full';
  const filters = new URLSearchParams({ context: '1' });
  if (exact) filters.set('exact', '1');
  if (showChannel && creator.trim()) filters.set('creator', creator.trim());
  if (kind === 'video' && duration) filters.set('duration', duration);
  if (kind === 'video' && order) filters.set('order', order);
  const mainQuery = !q || prefix || scope === 'simple' ? q : scope + ':' + q;
  const main = useResults(mainQuery, filters.toString(), revision, videoId);
  const transcript = useResults(
    kind === 'simple' && q && !prefix ? 'full:' + q : '',
    filters.toString(),
    revision,
    videoId,
  );
  const data = main?.data?.results;
  const videos = data?.video_results ?? [];
  const shown = kind === 'simple' && !allVideos ? videos.slice(0, config.grid_items || 3) : videos;
  const channels = data?.channel_results ?? [];
  const playlists = data?.playlist_results ?? [];
  const moments = transcript?.data?.results.fulltext_results ?? data?.fulltext_results ?? [];
  const empty = !videos.length && !channels.length && !playlists.length && !moments.length;
  const failed = main?.failed || transcript?.failed;
  const loading = !main || !transcript;
  const grid = 'grid-' + (config.grid_items || 3);
  const reset = () => {
    setExact(false);
    setCreator('');
    setDuration('');
    setOrder('');
  };
  const choose = (next: Scope) => {
    if (prefix) setTerm(q.slice(prefix.length + 1).trim());
    setScope(next);
    if (next !== 'video') {
      setDuration('');
      setOrder('');
    }
    if (next !== 'video' && next !== 'full') setCreator('');
  };
  const activeFilters =
    exact || (showChannel && !!creator) || (kind === 'video' && !!(duration || order));
  const fieldOpen = expanded || kind === 'full';
  const clear = () => {
    setTerm('');
    reset();
    setScope('simple');
    setParams(
      p => {
        p.delete('q');
        return p;
      },
      { replace: true },
    );
  };
  return (
    <>
      <title>ChannelVault | Search</title>
      <EmbeddableVideoPlayer videoId={videoId} />
      <div className="boxed-content cv-find">
        <h1>Search</h1>
        <div role="search" className="cv-find-box">
          <input
            autoFocus
            aria-label="Search library"
            type="search"
            autoComplete="off"
            placeholder={kind === 'full' ? 'What did they say?' : 'Search your library'}
            value={term}
            onChange={e => {
              setTerm(e.target.value);
              setAllVideos(false);
              setDeletion('');
            }}
            onKeyDown={e => {
              if (e.key === 'Escape') clear();
              if (e.key === 'Enter') refresh(true);
            }}
          />
          {term && <button onClick={clear}>Clear</button>}
          {kind !== 'full' && (
            <button aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
              Filters{activeFilters ? ' •' : ''}
            </button>
          )}
        </div>
        <nav aria-label="Search in" className="cv-scopes">
          {Object.entries(scopes).map(([id, label]) => (
            <button key={id} aria-pressed={kind === id} onClick={() => choose(id as Scope)}>
              {label}
            </button>
          ))}
        </nav>
        {fieldOpen && (
          <div className="cv-filters">
            {showChannel && (
              <label>
                Channel
                <input
                  value={creator}
                  placeholder="Any channel"
                  onChange={e => setCreator(e.target.value)}
                />
              </label>
            )}
            {kind === 'video' && (
              <>
                <label>
                  Duration
                  <select value={duration} onChange={e => setDuration(e.target.value)}>
                    <option value="">Any length</option>
                    <option value="short">Under 30 min</option>
                    <option value="medium">30 to 60 min</option>
                    <option value="long">Over an hour</option>
                  </select>
                </label>
                <label>
                  Sort by
                  <select value={order} onChange={e => setOrder(e.target.value)}>
                    <option value="">Best match</option>
                    <option value="newest">Newest</option>
                    <option value="oldest">Oldest</option>
                    <option value="shortest">Shortest</option>
                  </select>
                </label>
              </>
            )}
            <label>
              <input type="checkbox" checked={exact} onChange={e => setExact(e.target.checked)} />{' '}
              Exact phrase
            </label>
            {activeFilters && <button onClick={reset}>Clear filters</button>}
          </div>
        )}
        <div role="status">
          {deletion && <p>{deletion}</p>}
          {!q ? (
            <p>
              {kind === 'full'
                ? 'Search words in indexed captions.'
                : 'Enter a title, channel, playlist or words you remember hearing.'}
            </p>
          ) : (
            <>
              {loading && <p>Searching…</p>}
              {failed && (
                <p>
                  {transcript?.failed ? 'Caption search unavailable. ' : ''}
                  {main?.failed ? 'Search unavailable. ' : ''}
                  <button onClick={() => refresh(true)}>Retry</button>
                </p>
              )}
              {!loading && !failed && empty && (
                <p>
                  No matches. Try fewer words{activeFilters ? ' or clear your filters' : ''}.
                  {kind === 'full' && ' Only indexed captions are searchable.'}
                </p>
              )}
            </>
          )}
        </div>
        {videos.length > 0 && (
          <section>
            <Filterbar
              heading={'Videos · ' + videos.length}
              viewStyle="view_style_home"
              hideWatched="hide_watched"
              showSort={false}
              selectionOnly
              videos={shown}
              onDeleted={message => {
                setDeletion(message);
                refresh(true);
              }}
            />
            <div className={`video-list ${config.view_style_home} ${grid}`}>
              <VideoList
                videoList={shown}
                viewStyle={config.view_style_home}
                refreshVideoList={refresh}
              />
            </div>
            {kind === 'simple' && videos.length > (config.grid_items || 3) && (
              <button className="cv-more" onClick={() => setAllVideos(!allVideos)}>
                {allVideos ? 'Show fewer videos' : `Show all ${videos.length} videos`}
              </button>
            )}
          </section>
        )}
        {channels.length > 0 && (
          <section>
            <h2>Channels · {channels.length}</h2>
            <div className={`channel-list cv-channel-list ${config.view_style_channel} ${grid}`}>
              <ChannelList channelList={channels} refreshChannelList={refresh} />
            </div>
          </section>
        )}
        {playlists.length > 0 && (
          <section>
            <h2>Playlists · {playlists.length}</h2>
            <div className={`playlist-list ${config.view_style_playlist} ${grid}`}>
              <PlaylistList playlistList={playlists} setRefresh={refresh} />
            </div>
          </section>
        )}
        {moments.length > 0 && (
          <section>
            <h2>Spoken words · {moments.length}</h2>
            <div className="video-list list">
              <SubtitleList subtitleList={moments} />
            </div>
          </section>
        )}
        {(videos.length + channels.length + playlists.length >= 30 || moments.length >= 30) && (
          <p>Showing the top matches. Narrow your search for more specific results.</p>
        )}
        <details className="cv-help">
          <summary>Advanced search syntax</summary>
          <SearchExampleQueries />
        </details>
      </div>
    </>
  );
};
export default Search;
