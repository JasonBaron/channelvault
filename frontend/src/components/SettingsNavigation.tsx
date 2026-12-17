import { NavLink } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import useIsAdmin from '../functions/useIsAdmin';

const SettingsNavigation = () => {
  const isAdmin = useIsAdmin();

  return (
    <>
      <div className="info-box-item child-page-nav cv-settings-nav">
        <NavLink end to={Routes.SettingsDashboard}>
          <h3>Dashboard</h3>
        </NavLink>
        <NavLink end to={Routes.SettingsUser}>
          <h3>User</h3>
        </NavLink>

        {isAdmin && (
          <>
            <NavLink end to={Routes.SettingsApplication}>
              <h3>Application</h3>
            </NavLink>
            <NavLink end to={Routes.SettingsScheduling}>
              <h3>Scheduling</h3>
            </NavLink>
            <NavLink end to={Routes.SettingsActions}>
              <h3>Actions</h3>
            </NavLink>
          </>
        )}
      </div>
    </>
  );
};

export default SettingsNavigation;
