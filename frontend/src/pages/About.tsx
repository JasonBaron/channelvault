import { channelVaultBuild } from '../configuration/build';
import labsMark from '../jetrel-labs/jetrel-labs.svg';
import { supportUrl } from '../jetrel-labs/support';

const About = () => {
  return (
    <>
      <title>ChannelVault by JeTreL Labs | About</title>
      <div className="boxed-content">
        <div className="title-bar">
          <h1>About ChannelVault by JeTreL Labs</h1>
        </div>
        <div className="about-section">
          <h2>Self-hosted video archive and player</h2>
          <p className="cv-build">Build {channelVaultBuild}</p>
          <p>
            Download YouTube videos on your schedule, browse your library and search indexed
            captions.
          </p>
          <p>
            <a href="https://github.com/JasonBaron/channelvault" target="_blank" rel="noreferrer">
              ChannelVault on GitHub
            </a>
            {' · '}
            <a
              href="https://github.com/JasonBaron/channelvault/blob/main/CONTRIBUTING.md"
              target="_blank"
              rel="noreferrer"
            >
              How to contribute
            </a>
          </p>
        </div>
        <div className="about-section">
          <h2>
            <a className="cv-labs-link" href={supportUrl} target="_blank" rel="noreferrer">
              <img src={labsMark} width="38" height="38" alt="" /> JeTreL Labs
            </a>
          </h2>
          <p>
            ChannelVault is one of the projects I maintain at JeTreL Labs. Explore the other
            projects or help with testing and documentation.
          </p>
        </div>
        <div className="about-section">
          <h2>Built on Tube Archivist</h2>
          <p>
            ChannelVault builds on the work of the{' '}
            <a
              href="https://github.com/tubearchivist/tubearchivist"
              target="_blank"
              rel="noreferrer"
            >
              Tube Archivist contributors
            </a>
            . Original copyright notices and the GPLv3 license are retained.
          </p>
          <p>
            <a href="https://docs.tubearchivist.com" target="_blank" rel="noreferrer">
              Upstream guide
            </a>
            {' · '}
            <a
              href="https://hub.docker.com/r/bbilly1/tubearchivist"
              target="_blank"
              rel="noreferrer"
            >
              Docker Hub
            </a>
            {' · '}
            <a href="https://www.tubearchivist.com/discord" target="_blank" rel="noreferrer">
              Discord
            </a>
            {' · '}
            <a href="https://www.reddit.com/r/TubeArchivist/" target="_blank" rel="noreferrer">
              Reddit
            </a>
            {' · '}
            <a
              href="https://github.com/tubearchivist/tubearchivist#donate"
              target="_blank"
              rel="noreferrer"
            >
              Support Tube Archivist
            </a>
          </p>
        </div>
      </div>
    </>
  );
};

export default About;
