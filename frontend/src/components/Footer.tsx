import { Link } from 'react-router-dom';
import { channelVaultBuild } from '../configuration/build';
import Routes from '../configuration/routes/RouteList';
import { supportUrl } from '../jetrel-labs/support';
import { useAuthStore } from '../stores/AuthDataStore';

const Footer = () => {
  const currentYear = new Date().getFullYear();
  const { auth } = useAuthStore();
  const version = auth?.version;
  const taUpdate = auth?.ta_update;

  return (
    <div className="footer">
      <div className="boxed-content">
        <span>© 2021 - {currentYear} </span>
        <span className="cv-build">ChannelVault {channelVaultBuild}</span>{' '}
        <span>· Based on Tube Archivist {version} </span>
        {taUpdate?.version && (
          <>
            <span className="danger-zone">
              Upstream Tube Archivist {taUpdate.version} available
              {taUpdate.is_breaking && <span className="danger-zone">Breaking Changes!</span>}
            </span>{' '}
            <span>
              <a
                href={`https://github.com/tubearchivist/tubearchivist/releases/tag/${taUpdate.version}`}
                target="_blank"
              >
                Upstream Release
              </a>
            </span>
          </>
        )}
        <span className="cv-footer-links">
          <Link to={Routes.About}>About</Link> ·{' '}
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
