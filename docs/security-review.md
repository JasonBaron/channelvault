# Security review for develop build cv-39.1-a85f1226e2fa

Reviewed December 30, 2026 UTC. **Promotion pending.** This record covers [a85f1226](https://github.com/JasonBaron/channelvault/commit/a85f1226e2faf15dfcfe1f2f8195e8c5c35b44ae) and the Linux AMD64 application image from the [publish and Trivy run](https://github.com/JasonBaron/channelvault/actions/runs/52544442882). Scan the final build separately, including any rebuild from the same source.

- Manifest `ghcr.io/jasonbaron/channelvault@sha256:08e95c8c39c6542ce560d15f59b6d858f5929ed8ded2e69f364a062f04ec5214`
- Image ID `sha256:edc04bb7c91df8eccd7447bd1a1321e3eef61842cd3e18b3d14c869b35123af0` matched the scan report.

## Image findings

Trivy reported **0 Critical, 70 High, 145 Medium, 169 Low and 33 Unknown**. The 70 High matches represent 22 advisories. Comparing the raw results with [the previous develop build](https://github.com/JasonBaron/channelvault/actions/runs/52416559628) showed identical Critical and High records by package, installed version, advisory, severity and fixed version. No findings were removed from these counts.

All 69 Debian High matches below remain open. Trivy listed no fixed Debian version at scan time. Recheck vendor updates before promotion, rebuild when fixes land and repeat the indicated checks. A missing executable narrows the review but does not clear shared libraries. All IDs in this table have the prefix `CVE-`.

| Component | Matches | Advisories | Evidence and follow-up |
| --- | ---: | --- | --- |
| SQLite | 6 | 2026-119373, 2026-119374, 2026-119379, 2026-119586, 2026-154739, 2026-154740 | Python loads SQLite 3.46.1 with FTS5 and session support. Repeat migration, integrity and restore tests. |
| glibc and ACL | 3 | 2026-146838, 2026-54369 | Runtime and filesystem packages are installed. Repeat import and file permission tests. |
| curl | 4 | 2026-12064, 2026-8458 | Compose probes loopback with curl. Review other libcurl clients and retest readiness. |
| util-linux | 36 | 2026-76642, 2026-78408, 2026-78409, 2026-78410 | mount and nsenter are installed. Review runtime privileges and keep the stack unprivileged. |
| Kerberos | 12 | 2026-137717, 2026-144713, 2026-144715 | Libraries present. No krb5kdc or kadmind in the package inventory. Review optional authentication paths. |
| ncurses | 4 | 2025-69720 | Recheck terminal libraries on base image refresh. |
| systemd, dpkg and Perl | 4 | 2026-16742, 2026-91094, 2026-9538 | No systemd-homed, dpkg-source or Archive/Tar.pm in the package inventory. Recheck the installed file set after refresh. |

The remaining High match is [CVE-2025-47273](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf) in setuptools 70.3.0, fixed upstream in 78.1.1. Both system and application Python probes found only pip 26.3.1's bundled pkg_resources subset. Neither contained the affected setuptools.package_index module. Retain the match and repeat both probes on every build. Stop if either probe fails or the affected module appears.

## Source and dependencies

- [CodeQL and Compose](https://github.com/JasonBaron/channelvault/actions/runs/52544443124) passed. GitHub reported zero open code scanning alerts on develop at review time. The clean install job was skipped on this branch.
- [SonarQube Cloud](https://sonarcloud.io/dashboard?id=JasonBaron_channelvault&pullRequest=30) passed on PR #30. This covers the PR analysis only.
- Self-hosted SonarQube imported both coverage reports for `a85f1226` and measured 51.8% overall coverage. The initial develop gate returned OK with no new-code conditions evaluated. Recheck the next change against this baseline. The earlier failed gate applies to main at `b01eb3e2` with 12 new issues and 53.3% new-code coverage against 80% required.
- The develop baseline lists 45 bugs (40 unhandled promises, two duplicate fonts, two button types and a conditional rendering issue), 28 code smells and three security findings. Review the Critical temporary directory finding (S5443) in the disposable catalog test and rescan after changing the mount. Two Minor security findings remain open. Check startup privileges and the runtime user in the Dockerfile (S6471). Verify explicit HTTPS origins in TA_HOST behind a proxy because ta_host_parser defaults bare hosts to HTTP (S5332).
- [Python](https://github.com/JasonBaron/channelvault/actions/runs/52544442835) reported 68.2% line and 55.4% branch coverage. [Frontend](https://github.com/JasonBaron/channelvault/actions/runs/52544442983) reported 38.1% line and 22.4% branch coverage. Each artifact has its own scope.
- Dependabot alerts #1 and #2 cover the same Pillow 13.0.0 pin via backend/requirements.txt and requirements-dev.txt. [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) concerns ImageMath operations. No direct backend Python references were found. Neither alert listed a patched version. Keep both open, check transitive use and retest both environments after updating.

## Recovery and installation

The [manual](https://github.com/JasonBaron/channelvault/actions/runs/52544442882/job/162572817298) and [scheduled](https://github.com/JasonBaron/channelvault/actions/runs/52544442882/job/162572817320) drills passed against the manifest above. Both used the [pinned baseline](recovery-drill.md) at `476377a1`. A locally packaged installer pinned to the same candidate passed checksum verification and a fresh Docker install. Login, health and readiness returned HTTP 200. These tests used disposable data. A production library restore remains untested.

## Release decision

Keep the [release checks](release.md#security-snapshot) open until both Sonar analyses are attributed to the intended source, failed conditions are addressed and the release owner records a decision on each residual risk. Retain the raw scan and compare again at promotion. This application image scan excludes companion services and host packages.
