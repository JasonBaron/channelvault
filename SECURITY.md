# Security policy

[Report a vulnerability privately](https://github.com/JasonBaron/channelvault/security/advisories/new) through GitHub. Please keep sensitive details out of public issues, pull requests and discussions.

## Supported versions

ChannelVault is an independently maintained fork of Tube Archivist. Security fixes go to the current development branch.

| Build | Security support |
| --- | --- |
| Current `develop` branch and its latest published ChannelVault image | Supported |
| Older commits, pinned images and previous releases | Update to the fixed build. No separate backports. |
| Trial images and feature branches | Reports welcome during testing. No ongoing maintenance. |

For a pinned deployment, check the [published build](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml) and update your image digest to receive the fix. This policy covers ChannelVault only.

## Reporting a vulnerability

Sign in to GitHub and use **Security → Report a vulnerability** in this repository. Include what you can safely share.

- The ChannelVault build ID from the footer, commit or image digest.
- The affected feature, required permissions and relevant deployment details.
- Steps to reproduce on a system you own or have permission to test, the expected behavior and the actual impact.
- For a dependency finding, include the advisory ID, affected package, installed version and image digest.

Remove passwords, API keys, session cookies, OAuth tokens and personal data. Avoid attaching raw network captures, full logs or environment files.

## What to expect

I aim to acknowledge reports within seven days and post an update in the private report at least every 14 days while the investigation is active. These are best-effort targets for a personal project.

If I confirm the issue, I will work with you privately on the impact, mitigation, fix and disclosure timing. I will identify the fixed build or a workaround when available and discuss credit with you before publication.

If I need more information, I will ask in the private report. If I decline a report, I will explain why. You can reply with additional evidence for reconsideration.
