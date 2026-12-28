import { NavLink, useMatch } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import VaultIcon, { VaultIconName } from './VaultIcon';

interface NavigationItemProps {
  navigateTo: string;
  label: string;
  icon: VaultIconName;
  end?: boolean;
}

const NavigationItem = ({ label, navigateTo, icon, end }: NavigationItemProps) => {
  const inSettings = useMatch('/settings/*');
  return (
    <NavLink
      to={navigateTo}
      end={end}
      className={navigateTo === Routes.SettingsUser && inSettings ? 'cv-current' : undefined}
      aria-label={label}
      title={label}
    >
      <VaultIcon name={icon} />
      <span>{label}</span>
    </NavLink>
  );
};
export default NavigationItem;
