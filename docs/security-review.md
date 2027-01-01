# Security review

## Database images for the next release

The [Redis build](../docker_assets/redis/Dockerfile) keeps Redis 7.4.12 and updates BusyBox, OpenSSL and zlib packages from Alpine. Each build can pick up new package revisions. Use its manifest digest to reproduce an installation. The installer also pins the official Elasticsearch Wolfi 9.5.9 image from Elastic. Existing stacks and published archives retain their image settings.

Before promoting a build, CI compares both installer paths, recreates the databases and checks the Redis queue. Recovery runs start on stock images, use the new images on copied volumes and roll back to the untouched originals. Review the two remaining High matches from the initial Wolfi trial (Guava CVE-2026-102554 and OWASP HTML Sanitizer CVE-2025-66021) against each new report. Retest a vendor image update before changing the pin.

## Main build cv-76.1-1bee9cb72b98

[PR #54](https://github.com/JasonBaron/channelvault/pull/54) merged at [1bee9cb72b98](https://github.com/JasonBaron/channelvault/commit/1bee9cb72b9851061a6ac8f265ed9bd3da15f99e). Review the [release checks](release.md#security-snapshot) on each new image. The publish workflow scans the app and the Redis and Elasticsearch images that ran during the clean install. Incomplete scans and Critical findings block promotion. Review High findings in the `trivy-*` and `companion-scans-*` artifacts for each build. Recheck all three on the published build.

### Linux AMD64 baseline, December 31, 2026

| Image | Critical | High | Distinct High advisories |
| --- | ---: | ---: | ---: |
| [ChannelVault cv-76.1-1bee9cb72b98](https://github.com/JasonBaron/channelvault/actions/runs/53046442199) | 0 | 71 | 23 |
| Elasticsearch 9.5.5, previous default | 1 | 80 | 55 |
| Elasticsearch 9.5.9, new installs | 0 | 10 | 10 |
| Redis 7 Alpine | 0 | 13 | 5 |

Trivy counts package matches. Each requires individual review for exposure. Both installation paths and the manual and scheduled recovery drills passed on disposable data. The main image was pulled anonymously and verified against the scanned image ID. Existing library upgrades remain outside this alpha’s supported scope.

- **Self-hosted SonarQube** passed with 91.3% overall coverage, 91.6% on new code, 93.4% line coverage and 86.4% branch coverage. It reported zero bugs, vulnerabilities, code smells or hotspots.
- **[SonarCloud](https://sonarcloud.io/dashboard?id=JasonBaron_channelvault)** passed the gate. The full main analysis had 17 Major findings even though the PR had none. Seven concerned Python source builds, six dependency locking, two npm lifecycle scripts and two HTTPS redirect policies. These findings concern building and updating software. Keep image builds on trusted runners and review the optional yt-dlp updater separately.
- **GitHub** reported no open CodeQL alerts and two Moderate Dependabot alerts for the same [Pillow advisory](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9). No patch was listed in the reports at review time.

- **App.** Trivy listed no fixed version for 70 Debian High matches. The remaining [setuptools match](https://github.com/advisories/GHSA-5rjg-fvgr-3xxf) is retained. Both runtime checks confirmed the affected module was absent. Rebuild and repeat the checks after base image updates.
- **Elasticsearch.** The [certificate package finding](https://access.redhat.com/security/cve/CVE-2026-114406) cleared in 9.5.9. Five High matches list package fixes in Guava, the OWASP HTML sanitizer, shadow-utils and SQLite. Recheck the next vendor image. Keep database upgrades separate from [app updates](upgrade.md).
- **Redis.** Trivy listed fixes for all 13 High matches in BusyBox and OpenSSL packages. Recheck the upstream tag and retest queue persistence on a refreshed image. Neither installer publishes Redis or Elasticsearch ports.

### Reproduce the comparison

Use one current Trivy database. Replace the app reference with the exact release digest when reviewing a different build. Record the resolved companion digests because tags can change.

```bash
for image in \
  ghcr.io/jasonbaron/channelvault@sha256:c381dfab098108b4d7e24e88f0ec7cc1d0267527432b929b6337d0c2388a7cc8 \
  docker.elastic.co/elasticsearch/elasticsearch:9.5.9 \
  redis:7-alpine
do
  trivy image --image-src remote --platform linux/amd64 --scanners vuln "$image" || exit 1
done
```

## Historical reviews

<details>
<summary>Earlier development builds and package reviews</summary>

## Previous preview cv-61.1-62097245a067

[Build cv-61.1-62097245a067](https://github.com/JasonBaron/channelvault/actions/runs/52888568603) tested and scanned the Linux AMD64 app image `ghcr.io/jasonbaron/channelvault@sha256:ce8ddbbf4b403b25d1fd296729ce1477c575096e5691ac397ba9f11ebd761723`.

- Trivy reported **0 Critical and 71 High package matches across 23 advisories**. The report listed no fixed version for 70 Debian matches. Recheck these on each rebuild.
- The other High match was pip's bundled setuptools metadata. Both Python environments passed the check for absence of `setuptools.package_index`. The raw report retains the match.
- Self-hosted SonarQube passed at `62097245a067` with 90.3% overall coverage, 93.1% on new code and zero reported bugs, vulnerabilities or code smells.

For each candidate, review the [publish workflow](https://github.com/JasonBaron/channelvault/actions/workflows/channelvault-ghcr.yml) for its own image ID, scan and recovery results. A clean source scan does not resolve operating system findings. Check the database and Redis images separately.

## Previous preview cv-59.1-bce97266092c

[Source revision](https://github.com/JasonBaron/channelvault/commit/bce97266092c89acad0d1636c486c6ef57ed9c5f) · [Build, Trivy and recovery checks](https://github.com/JasonBaron/channelvault/actions/runs/52875647059)

This historical review covers the Linux AMD64 development image `ghcr.io/jasonbaron/channelvault@sha256:c00737d697acd7b08b8fec62f28bc3698bdb99984ceea6bf910c20697a0afe01`. The installer checksum and revision matched. Fresh installation, restart and both recovery drills passed on disposable data. A populated library restore remains unverified.

- Self-hosted SonarQube passed with 90.3% overall coverage, 92.8% on new code and zero new issues. Two Minor security findings remain. Review the default container user (S6471) and use an explicit HTTPS URL behind a proxy because bare hostnames default to HTTP (S5332).
- Trivy reported **0 Critical, 71 High, 160 Medium, 169 Low and 33 Unknown**. The High findings cover 23 advisories, unchanged from build #47. The report lists no fixed version for 70 Debian matches. The remaining match is CVE-2025-47273 in pip’s bundled setuptools metadata (70.3.0). The image check verified that the affected `package_index` module was absent. Keep the match visible and recheck it on rebuild.
- Two Medium alerts for the same Pillow advisory (CVE-2026-137940) cover the runtime and development requirements. No fixed version was listed at review time. Recheck both before release.

This review covers the app image only. Review the companion images, final release digest and [promotion checklist](release.md#security-snapshot) separately.

## Historical review for cv-40.1-72145be31e7f

Reviewed December 30, 2026 UTC. **Promotion pending.** This record covers [72145be3](https://github.com/JasonBaron/channelvault/commit/72145be31e7fdeb5983f990c694011bce823748f) and the Linux AMD64 application image from the [publish and Trivy run](https://github.com/JasonBaron/channelvault/actions/runs/52668692120). Scan the final build separately, including any rebuild from the same source.

- Manifest `ghcr.io/jasonbaron/channelvault@sha256:c39c044abf92d7341086ff33efecf43b95cfcd5b65b53c926da120f857d1f4b6`
- Image ID `sha256:fd2ba19714eb01ac211fc34cffc2ae31a3ebb533b54650d383d267d0a8d91c4b` matched the scan report.

## Image findings

Trivy reported **0 Critical, 70 High, 145 Medium, 169 Low and 33 Unknown**. The 70 High matches represent 22 advisories. The publish workflow comparison with [the previous develop build](https://github.com/JasonBaron/channelvault/actions/runs/52544442882) showed identical Critical and High records by package, installed version, advisory, severity and fixed version. No findings were removed from these counts.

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

- [CodeQL and Compose](https://github.com/JasonBaron/channelvault/actions/runs/52668692118) passed. GitHub reported zero open code scanning alerts on develop at review time. The clean install job was skipped on this branch.
- [SonarQube Cloud](https://sonarcloud.io/dashboard?id=JasonBaron_channelvault&pullRequest=31) passed on PR #31. This covers the PR analysis only.
- Self-hosted SonarQube imported both reports at `72145be3` and measured 53.4% overall coverage, up from 51.8%. New issues and duplicate lines were both zero. The only failed condition was new-code coverage, 58.7% against 80% required. Prioritize the User Settings, channel picker, video and filter controls in browser tests.
- Open findings fell from 76 to 17. The 45 bugs and the Critical catalog test finding (S5443) cleared. There are 15 code smells. Two Minor security findings remain open. Check startup privileges and the runtime user in the Dockerfile (S6471). Verify explicit HTTPS origins in TA_HOST behind a proxy because ta_host_parser defaults bare hosts to HTTP (S5332).
- [Python](https://github.com/JasonBaron/channelvault/actions/runs/52668692029) reported 68.2% line and 55.4% branch coverage. [Frontend](https://github.com/JasonBaron/channelvault/actions/runs/52668692082) reported 42.8% line and 26.5% branch coverage. Each artifact has its own scope.
- Dependabot alerts #1 and #2 cover the same Pillow 13.0.0 pin via backend/requirements.txt and requirements-dev.txt. [CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9) concerns ImageMath operations. No direct backend Python references were found. Neither alert listed a patched version. Keep both open, check transitive use and retest both environments after updating.

## Recovery and installation

The [manual](https://github.com/JasonBaron/channelvault/actions/runs/52668692120/job/162996152888) and [scheduled](https://github.com/JasonBaron/channelvault/actions/runs/52668692120/job/162996152913) drills passed against the manifest above. Both used the [pinned baseline](recovery-drill.md) at `476377a1`. The clean installer check was last run locally on `a85f1226`. Repeat it on the release image. The running `72145be3` stack passed all seven readiness checks. Both recovery drills used disposable data. A production library restore remains untested.

## Release decision

Keep the [release checks](release.md#security-snapshot) open until both Sonar analyses are attributed to the intended source, failed conditions are addressed and the release owner records a decision on each residual risk. Retain the raw scan and compare again at promotion. This application image scan excludes companion services and host packages.

</details>
