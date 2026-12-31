# ChannelVault by JeTreL Labs

Save a YouTube video now, catch up on a channel overnight or search your archive for something you remember hearing. ChannelVault runs on your own server and plays your saved videos in a browser.

[Install](docs/install.md) · [Upgrade](docs/upgrade.md) · [Screenshots](SHOWCASE.MD) · [Roadmap](ROADMAP.md) · [Community](https://www.reddit.com/r/ChannelVault/)

[![ChannelVault Library in Cinema view with eight sample videos](assets/demo/library.png)](SHOWCASE.MD)

## Get started

I use ChannelVault daily. The first public release is in testing. Until the first `:latest` image is published, enable `:nightly` in `.env` to try the verified development build.

**Start with an empty library.** If you already run ChannelVault or Tube Archivist, follow the [upgrade guide](docs/upgrade.md) to keep your existing data and settings.

### Run with Docker Compose

On Linux AMD64 with Docker Compose v2, create a new folder for your installation.

1. Save [compose.yaml](quickstart/compose.yaml) and [the settings template](quickstart/.env.example) in that folder. Use GitHub’s **Download raw file** button. Rename the template to `.env`.
2. Set `CV_PASSWORD` and `DATABASE_PASSWORD` to different random passwords. Create an empty `videos` folder writable by UID 1000 or point `VIDEO_FOLDER` at one.
3. From the installation folder, run

```bash
docker compose up -d
```

Give it a few minutes, then open [localhost:8000](http://localhost:8000) on the Docker host. Sign in as `admin` with `CV_PASSWORD`. Keep `.env` private. Anyone with Docker access can read these settings.

The default `:latest` follows verified releases from `main`. To follow verified `develop` builds instead, uncomment this line in `.env` before starting.

```dotenv
CHANNELVAULT_IMAGE=ghcr.io/jasonbaron/channelvault:nightly
```

For a remote server, file-based passwords or startup help, see the [install guide](docs/install.md). For a repeatable deployment, use a [specific build or digest](docs/image-sources.md).

## Try it out

- **Save one video.** On Overview, choose **Download videos**, paste a link and click **Download now**. You can leave the rest of the channel alone.
- **Follow a channel.** Choose **Download channel** or set [channel rules](docs/channel-policies.md). Use an [overnight window](docs/getting-started.md#overnight-downloads) to control when the queue runs.
- **Find your place.** Search [indexed captions](docs/library.md), switch to audio or keep watching in the small player as you browse. Resume a playlist the next day.
- **Use Plex.** [Preview a playlist export or import playback](docs/plex.md). Automatic sync is experimental and off by default.

## Why I built it

I found [Tube Archivist](https://github.com/tubearchivist/tubearchivist) while looking for a way to automate my YouTube downloads. I was about to write my own app. Tube Archivist had great bones, got me most of the way there and already had a Plex integration. Even better.

As my library grew, I wanted more control over what I saved, what ran overnight and how I picked up where I left off. I forked it to get those things working the way I wanted. Before I knew it, ChannelVault had taken on a life of its own.

I’m grateful to the Tube Archivist team for the foundation. I built ChannelVault for my own setup, and at this point I think it’s worth sharing.

I’ve spent more than 20 years working in SaaS and software development, mostly on the DevOps side. I used AI to help with a lot of the changes in ChannelVault. It let me move faster, try things on my own server and spend more time working through what did and didn’t fit the way I use my library.

## Testing and security

See the [recorded scan results and open findings](docs/security-review.md), [release checklist](docs/release.md) and [GitHub checks](https://github.com/JasonBaron/channelvault/actions). Please keep test deployments private.

## Feedback and support

Ask questions in [r/ChannelVault](https://www.reddit.com/r/ChannelVault/), [report a bug](https://github.com/JasonBaron/channelvault/issues/new/choose) or [contribute](CONTRIBUTING.md). Report security issues [privately](SECURITY.md).

ChannelVault is part of JeTreL Labs. [Sponsoring my work](https://github.com/sponsors/JasonBaron) is optional. All features are available to everyone. You can also [support Tube Archivist](UPSTREAM_README.md#donate).

ChannelVault is an independent fork. It retains the original copyright notices and [GPLv3 license](LICENSE). See the [original Tube Archivist README](UPSTREAM_README.md) for upstream credits.
