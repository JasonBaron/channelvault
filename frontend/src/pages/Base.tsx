import { usePerformance } from '../functions/usePerformance';
import { Outlet, useLoaderData, useSearchParams } from 'react-router-dom';
import './Vault.css';
import ActivityProvider from '../components/ActivityProvider';
import useLocalPreference from '../functions/useLocalPreference';
import PlaybackHost from '../components/PlaybackHost';
import RequestNotice from '../components/RequestNotice';
import Footer from '../components/Footer';
import Colours from '../configuration/colours/Colours';
import { UserConfigType } from '../api/actions/updateUserConfig';
import { useCallback, useEffect } from 'react';
import { useSidebarOrder } from '../functions/useSidebarOrder';
import Navigation from '../components/Navigation';
import { useAuthStore } from '../stores/AuthDataStore';
import { useUserConfigStore } from '../stores/UserConfigStore';
import { useUserAccountStore } from '../stores/UserAccountStore';
import { UserAccountType } from '../api/loader/loadUserAccount';
import { useAppSettingsStore } from '../stores/AppSettingsStore';
import { AppSettingsConfigType } from '../api/loader/loadAppsettingsConfig';

type TaUpdateType = {
  version?: string;
  is_breaking?: boolean;
};

export type AuthenticationType = {
  response: string;
  user: number;
  version: string;
  ta_update: TaUpdateType;
};

type BaseLoaderData = {
  userConfig: UserConfigType;
  userAccount: UserAccountType;
  appSettings: AppSettingsConfigType;
  auth: AuthenticationType;
};

export type OutletContextType = {
  sidebar: ReturnType<typeof useSidebarOrder>;
  startInLibrary: boolean;
  setStartInLibrary: (value: boolean) => void;
  cinema: boolean;
  setCinema: (enabled: boolean) => void;
  currentPage: number;
  setCurrentPage: (page: number) => void;
};

const Base = () => {
  usePerformance();
  const [searchParams, setSearchParams] = useSearchParams();
  const { setAuth } = useAuthStore();
  const { setUserConfig } = useUserConfigStore();
  const { setUserAccount } = useUserAccountStore();
  const { setAppSettingsConfig } = useAppSettingsStore();

  const { userConfig, userAccount, appSettings, auth } = useLoaderData() as BaseLoaderData;
  const sidebar = useSidebarOrder(auth.user);
  const [collapsed, setCollapsed] = useLocalPreference(auth.user, 'sidebar-collapsed', false);
  const [startInLibrary, setStartInLibrary] = useLocalPreference(
    auth.user,
    'start-in-library',
    false,
  );
  const [cinema, setCinema] = useLocalPreference(auth.user, 'cinema', true);
  const currentPageFromUrl = Number(searchParams.get('page'));
  const currentPage = Number.isNaN(currentPageFromUrl) ? 0 : currentPageFromUrl;

  useEffect(() => {
    setAuth(auth);
    setUserConfig(userConfig);
    setUserAccount(userAccount);
    setAppSettingsConfig(appSettings);

    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const setCurrentPage = useCallback(
    (page: number) => {
      setSearchParams(params => {
        if (page === 0) {
          params.delete('page');
        } else {
          params.set('page', page.toString());
        }

        return params;
      });
    },
    [setSearchParams],
  );

  return (
    <>
      <Colours />
      <ActivityProvider>
        <div className="cv-shell" data-collapsed={collapsed}>
          <Navigation
            order={sidebar.order}
            collapsed={collapsed}
            toggle={() => setCollapsed(!collapsed)}
          />
          <div className="cv-page">
            <main className="main-content">
              <RequestNotice />
              <PlaybackHost key={auth.user}>
                <Outlet
                  context={{
                    currentPage,
                    setCurrentPage,
                    cinema,
                    setCinema,
                    sidebar,
                    startInLibrary,
                    setStartInLibrary,
                  }}
                />
              </PlaybackHost>
            </main>
            <Footer />
          </div>
        </div>
      </ActivityProvider>
    </>
  );
};

export default Base;
