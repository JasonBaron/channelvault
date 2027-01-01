import { matchPath, useLocation } from 'react-router-dom';
import { channelVaultBuild } from '../configuration/build';
import Routes from '../configuration/routes/RouteList';
import VaultIcon from './VaultIcon';
import './HelpLink.css';

const pages = [
  [Routes.Overview, 'overview'],
  [Routes.Library, 'library'],
  [Routes.Channels + '*', 'channels'],
  [Routes.Playlists + '*', 'playlists'],
  [Routes.Video(':videoId'), 'player'],
  [Routes.Downloads, 'downloads'],
  [Routes.Processing, 'processing'],
  [Routes.Jobs, 'jobs'],
  [Routes.Search, 'search'],
  [Routes.SettingsUser, 'user'],
  [Routes.SettingsApplication, 'application'],
  [Routes.SettingsActions, 'actions'],
  [Routes.SettingsScheduling, 'scheduling'],
  [Routes.About, 'support'],
] as const;

type Topic = (typeof pages)[number][1] | 'login' | 'README';
type Props = {
  topic: Topic;
  section?: string;
  children: string;
  sidebar?: boolean;
};

// Published builds end with the revision. Keep old installations on their own guide.
const revision = /^cv-\d+\.\d+-([a-f0-9]{12})$/.exec(channelVaultBuild)?.[1] ?? 'develop';

export function HelpLink({ topic, section, children, sidebar }: Props) {
  const guide = 'https://github.com/JasonBaron/channelvault/blob/' + revision + '/docs/help/';
  const title = children + ' (opens in a new tab)';
  return (
    <a
      href={guide + topic + '.md' + (section ? '#' + section : '')}
      className={sidebar ? undefined : 'cv-help-link'}
      target="_blank"
      rel="noopener noreferrer"
      aria-label={title}
      title={title}
    >
      {sidebar && <VaultIcon name="help" />}
      <span>{children}</span>
      {!sidebar && <VaultIcon name="external" />}
    </a>
  );
}

export function PageHelp() {
  const { pathname } = useLocation();
  const topic = pages.find(([path]) => matchPath(path, pathname))?.[1] ?? 'README';
  return (
    <HelpLink topic={topic} sidebar>
      Page help
    </HelpLink>
  );
}
