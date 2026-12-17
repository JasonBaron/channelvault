import { NavLink } from 'react-router-dom';
import VaultIcon, { VaultIconName } from './VaultIcon';

interface NavigationItemProps {
  navigateTo: string;
  label: string;
  icon: VaultIconName;
  end?: boolean;
}

const NavigationItem = ({ label, navigateTo, icon, end }: NavigationItemProps) => (
  <NavLink to={navigateTo} end={end} aria-label={label} title={label}>
    <VaultIcon name={icon} />
    <span>{label}</span>
  </NavLink>
);

export default NavigationItem;
