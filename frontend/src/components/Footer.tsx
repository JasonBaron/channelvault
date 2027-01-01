import { HelpLink } from './HelpLink';
import { UpdateNotice } from './UpdateSettings';
import useIsAdmin from '../functions/useIsAdmin';
import { Link } from 'react-router-dom';
import { channelVaultBuild } from '../configuration/build';
import Routes from '../configuration/routes/RouteList';
import { supportUrl } from '../jetrel-labs/support';
import { useAuthStore } from '../stores/AuthDataStore';

const Footer = () => {
  const currentYear = new Date().getFullYear();
  const { auth } = useAuthStore();
  const version = auth?.version;
  const isAdmin = useIsAdmin();

  return (
    <div className="footer">
      <div className="boxed-content">
        <span>© 2021 - {currentYear} </span>
        <span className="cv-build">ChannelVault {channelVaultBuild}</span>{' '}
        <span>· Based on Tube Archivist {version} </span>
        {isAdmin && <UpdateNotice />}
        <span className="cv-footer-links">
          <HelpLink topic="README">All help</HelpLink> · <Link to={Routes.About}>About</Link> ·{' '}
          <a href="https://github.com/JasonBaron/channelvault" target="_blank" rel="noreferrer">
            GitHub
          </a>{' '}
          ·{' '}
          <a href="https://www.reddit.com/r/ChannelVault/" target="_blank" rel="noreferrer">
            r/ChannelVault
          </a>{' '}
          ·{' '}
          <a href={supportUrl} target="_blank" rel="noreferrer">
            JeTreL Labs
          </a>
        </span>
      </div>
    </div>
  );
};

export default Footer;
