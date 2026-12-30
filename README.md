# ChannelVault by JeTreL Labs

A self-hosted YouTube archive and player. Choose what to save, schedule downloads and find the part of a video you remember by searching its captions.

**[Install with Docker Compose](docs/install.md)** · [Upgrade](docs/upgrade.md) · [Screenshots](SHOWCASE.MD) · [Roadmap](ROADMAP.md) · [Community](https://www.reddit.com/r/ChannelVault/)

![ChannelVault download queue with sample data](assets/channelvault-downloads.png)

## Why I built it

I found [Tube Archivist](https://github.com/tubearchivist/tubearchivist) while looking for a way to automate my YouTube downloads. I was about to write my own app. Tube Archivist had great bones, got me most of the way there and already had a Plex integration. Even better.

As my library grew, I wanted more control over what I saved, what ran overnight and how I picked up where I left off. I forked it to get those things working the way I wanted. Before I knew it, ChannelVault had taken on a life of its own.

I’m grateful to the Tube Archivist team for the foundation. I built ChannelVault for my own setup, and at this point I think it’s worth sharing.

I’ve spent more than 20 years working in SaaS and software development, mostly on the DevOps side. I used AI to help with a lot of the changes in ChannelVault. It let me move faster, try things on my own server and spend more time working through what did and didn’t fit the way I use my library.

## What I’ve added

- **Channel rules.** Keep just the Shorts from one channel and audio from another. Set comment indexing separately and [preview cleanup](docs/channel-policies.md) before removing media.
- **Overnight downloads.** Choose a [download window](docs/getting-started.md#overnight-downloads), rotate between channels and check what finished in the morning.
- **Playlists and history.** Play or listen in order, queue missing videos and resume the next day. Dismiss a suggestion without losing your place in [Watch history](docs/library.md).
- **Search.** Filter the library by channel or jump to [spoken words](docs/library.md) in indexed captions.
- **Optional Plex sync.** [Preview an ordered playlist export or import playback](docs/plex.md). Automatic playlist pushes and playback imports are experimental and disabled by default.
- **Maintenance and security.** Automated tests, dependency updates, CodeQL and Trivy image scans accompany changes to [credential storage](docs/credentials.md). See [how releases are checked](docs/release.md).

## Trying the public alpha

ChannelVault builds on a mature archive. The first public alpha is about testing the changes across different servers, storage layouts and browsers. Anyone is welcome to try it. Use an empty library first.

Check [GitHub Releases](https://github.com/JasonBaron/channelvault/releases) for a tested installer. Until one is posted, the [source checkout](docs/install.md#testing-from-a-checkout) is for development testing. The first target is Linux AMD64 with Docker Compose. YouTube is the supported source.

After setup, [save one video](docs/getting-started.md) before adding subscriptions. Already running ChannelVault or Tube Archivist? Read the [upgrade and recovery steps](docs/upgrade.md) before changing anything.

## Security checks

The [December 30, 2026 review](docs/security-review.md) covers the develop image at `72145be3`. Trivy reported **0 Critical and 70 High package matches across 22 CVEs**. Self-hosted SonarQube reported zero new issues and failed the coverage gate with 58.7% on new code against 80% required. See the [release checklist](docs/release.md#security-snapshot) and [current checks](https://github.com/JasonBaron/channelvault/actions).

## Feedback and support

Ask questions in [r/ChannelVault](https://www.reddit.com/r/ChannelVault/), [report a bug](https://github.com/JasonBaron/channelvault/issues/new/choose) or [contribute](CONTRIBUTING.md). Report security issues [privately](SECURITY.md).

ChannelVault is part of JeTreL Labs. [Sponsoring my work](https://github.com/sponsors/JasonBaron) is optional. All features are available to everyone. You can also [support Tube Archivist](UPSTREAM_README.md#donate).

ChannelVault is an independent fork. It retains the original copyright notices and [GPLv3 license](LICENSE). See the [original Tube Archivist README](UPSTREAM_README.md) for upstream credits.
