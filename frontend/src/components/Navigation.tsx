import { useEffect, useRef } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import NavigationItem from './NavigationItem';
import logOut from '../api/actions/logOut';
import useIsAdmin from '../functions/useIsAdmin';
import VaultIcon from './VaultIcon';
import { channelVaultBuild } from '../configuration/build';

const Navigation = ({ collapsed, toggle }: { collapsed: boolean; toggle: () => void }) => {
  const isAdmin = useIsAdmin();
  const navigate = useNavigate();
  const drawer = useRef<HTMLDialogElement>(null);
  const close = () => drawer.current?.close();

  useEffect(() => {
    const desktop = window.matchMedia('(min-width: 701px)');
    desktop.addEventListener('change', close);
    return () => desktop.removeEventListener('change', close);
  }, []);

  const brand = (
    <Link to={Routes.Home} className="cv-brand" aria-label="ChannelVault home">
      <img alt="" width="32" height="32" src="/img/channelvault.svg" />
      <span>ChannelVault</span>
    </Link>
  );

  const links = (
    <nav aria-label="Main">
      <h2>Browse</h2>
      <NavigationItem label="Library" icon="library" navigateTo={Routes.Home} />
      <NavigationItem label="Channels" icon="channels" navigateTo={Routes.Channels} />
      <NavigationItem label="Playlists" icon="playlists" navigateTo={Routes.Playlists} />
      <NavigationItem label="Search" icon="search" navigateTo={Routes.Search} />
      <h2>Manage</h2>
      {isAdmin && (
        <>
          <NavigationItem label="Downloads" icon="downloads" navigateTo={Routes.Downloads} />
          <NavigationItem label="Jobs" icon="list" navigateTo={Routes.Jobs} />
          <NavigationItem label="Processing" icon="processing" navigateTo={Routes.Processing} />
          <NavigationItem label="Schedule" icon="schedule" navigateTo={Routes.SettingsScheduling} />
        </>
      )}
      <NavigationItem label="Settings" icon="settings" navigateTo={Routes.SettingsDashboard} end />
      <div className="cv-spacer" />
      <Link to={Routes.About} title="About ChannelVault" className="cv-version">
        <span>Build {channelVaultBuild}</span>
      </Link>
      <button
        type="button"
        aria-label="Log out"
        title="Log out"
        onClick={async () => {
          close();
          await logOut();
          navigate(Routes.Login);
        }}
      >
        <VaultIcon name="logout" />
        <span>Log out</span>
      </button>
    </nav>
  );
  return (
    <>
      <aside className="cv-rail">
        <div className="cv-brand-row">
          {brand}
          <button
            type="button"
            title={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
            aria-expanded={!collapsed}
            onClick={toggle}
          >
            <VaultIcon name="panel" />
          </button>
        </div>
        {links}
      </aside>
      <div className="cv-mobile">
        <button
          type="button"
          aria-label="Open navigation"
          aria-haspopup="dialog"
          onClick={() => drawer.current?.showModal()}
        >
          <VaultIcon name="menu" />
        </button>
        {brand}
      </div>
      <dialog
        className="cv-drawer"
        ref={drawer}
        aria-label="Navigation"
        onClick={event => {
          if (event.target === event.currentTarget || (event.target as Element).closest('a'))
            close();
        }}
      >
        <div className="cv-rail">
          <div className="cv-brand-row">
            {brand}
            <button type="button" aria-label="Close navigation" onClick={close}>
              <VaultIcon name="close" />
            </button>
          </div>
          {links}
        </div>
      </dialog>
    </>
  );
};
export default Navigation;
