# Security review for develop build cv-38.1-f6010ff4aebf

Reviewed December 29, 2026 UTC. **Promotion pending.** This record covers [f6010ff4](https://github.com/JasonBaron/channelvault/commit/f6010ff4aebf572adf8cf5af121377663a1a5f1c) and the Linux AMD64 application image from the [publish and Trivy run](https://github.com/JasonBaron/channelvault/actions/runs/52416559628). Scan the final build separately, including any rebuild from the same source.

- Manifest `ghcr.io/jasonbaron/channelvault@sha256:2bc34ea47c6f5fda31701bab7f87555d4b512301486105fd3f1fb60859e9a12e`
- Image ID `sha256:b8629a5e8040ca2d397306868605d396ac6f4fde12fb8b4175ad635fa10fbd90` matched the scan report.

## Image findings

Trivy reported **0 Critical, 70 High, 148 Medium, 166 Low and 31 Unknown**. The 70 High matches represent 22 advisories. Comparing the raw results with a December 29 UTC rescan of [6db027ff](https://github.com/JasonBaron/channelvault/actions/runs/52397957594) showed identical Critical and High records by package, installed version, advisory, severity and fixed version. No findings were removed from these counts.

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

- [CodeQL and Compose](https://github.com/JasonBaron/channelvault/actions/runs/52416559691) passed. GitHub reported zero open code scanning alerts on develop at review time. The clean install job was skipped on this branch.
- [SonarQube Cloud](https://sonarcloud.io/dashboard?id=JasonBaron_channelvault&pullRequest=29) passed on PR #29. This covers the PR analysis only.
- Self-hosted SonarQube reported a failed gate with 12 new issues, 53.3% new-code coverage against 80% required and 48.8% overall coverage. The analysis revision could not be verified. Reconcile the commit and coverage imports before sign-off. Two Minor security findings remain open. Check startup privileges and the runtime user in the Dockerfile (S6471). Verify explicit HTTPS origins in TA_HOST behind a proxy because ta_host_parser defaults bare hosts to HTTP (S5332).
- [Python](https://github.com/JasonBaron/channelvault/actions/runs/52416559605) reported 68.6% line and 55.6% branch coverage. [Frontend](https://github.com/JasonBaron/channelvault/actions/runs/52416559777) reported 38.1% line and 22.4% branch coverage. Each artifact has its own scope.
- Dependabot alerts #1 and #2 cover the same Pillow 13.0.0 pin via backend/requirements.txt and requirements-dev.txt. [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) concerns ImageMath operations. No direct backend Python references were found. Neither alert listed a patched version. Keep both open, check transitive use and retest both environments after updating.

## Release decision

Keep the [release checks](release.md#security-snapshot) open until both Sonar analyses are attributed to the intended source, failed conditions are addressed and the release owner records a decision on each residual risk. Retain the raw scan and compare again at promotion. This application image scan excludes companion services and host packages.
