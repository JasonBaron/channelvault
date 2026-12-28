# ChannelVault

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
- **Optional Plex sync.** [Preview an ordered playlist export or import playback](docs/plex.md). This integration is experimental and scheduled imports start off.
- **Maintenance and security.** Automated tests, dependency updates, CodeQL and Trivy image scans accompany changes to [credential storage](docs/credentials.md). See [how releases are checked](docs/release.md).

## Trying the public alpha

ChannelVault builds on a mature archive. The first public alpha is about testing the changes across different servers, storage layouts and browsers. Anyone is welcome to try it. Use an empty library first.

Check [GitHub Releases](https://github.com/JasonBaron/channelvault/releases) for a tested installer. Until one is posted, the [source checkout](docs/install.md#testing-from-a-checkout) is for development testing. The first target is Linux AMD64 with Docker Compose. YouTube is the supported source.

After setup, [save one video](docs/getting-started.md) before adding subscriptions. Already running ChannelVault or Tube Archivist? Read the [upgrade and recovery steps](docs/upgrade.md) before changing anything.

## Security checks

On December 28, 2026 (UTC), both SonarQube checks passed for [`2f9f63f4`](https://github.com/JasonBaron/channelvault/commit/2f9f63f46b091946890b929bb770ce9765c3ab06). [Trivy](https://github.com/JasonBaron/channelvault/actions/runs/52220991850) found **0 Critical and 70 High package matches across 22 CVEs** in that Linux AMD64 test image. The later review of `476377a1` reported a failed self-hosted gate. See the [review and remaining risks](docs/release.md#security-snapshot) and [current checks](https://github.com/JasonBaron/channelvault/actions).

## Feedback and support

Ask questions in [r/ChannelVault](https://www.reddit.com/r/ChannelVault/), [report a bug](https://github.com/JasonBaron/channelvault/issues/new/choose) or [contribute](CONTRIBUTING.md). Report security issues [privately](SECURITY.md).

ChannelVault is part of JeTreL Labs. [Sponsoring my work](https://github.com/sponsors/JasonBaron) is optional. All features are available to everyone. You can also [support Tube Archivist](UPSTREAM_README.md#donate).

ChannelVault is an independent fork. It retains the original copyright notices and [GPLv3 license](LICENSE). See the [original Tube Archivist README](UPSTREAM_README.md) for upstream credits.
