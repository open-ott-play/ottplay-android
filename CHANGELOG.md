# Changelog

All notable changes to the OTTPlay native Android client are recorded here. This
file is the release body: the release pipeline publishes the section for the
released base version, so a version's section must exist before its first
candidate.

## [0.3.1] - Unreleased

### Changed

- chore(deps): update github actions and reusable workflows (#211)

### Upgrade

TODO(release-owner)

### Security

TODO(release-owner)

## [0.3.0] - 2026-12-20

### Changed

- Releases are cut through the estate's channel pipeline (`beta` → `rc` →
  `stable`) rather than a derived `preview` tag with an in-place promotion.
  `version.properties` is now a version source the pipeline owns: `versionName`
  keeps the released base and `versionCode` is the candidate's allocated native
  build number, which exceeds every published preview counter without a hand
  edit.
- The separate `production` channel is gone with the derived-tag model. Preview
  and stable have always shared one application ID
  (`play.ott.foss.nativeapp.preview`) and one certificate, and stable still
  promotes the qualified release-candidate bytes without rebuilding them. The
  separate production application (`play.ott.foss.nativeapp`) has never been
  published and has no configured signing identity; it is no longer part of the
  release pipeline.
- Publication requires the exact commit's host, phone API 35 and Android TV API 36
  jobs to have succeeded, read by `scripts/release-matrix.py` before any
  candidate is built.
- Signed artifacts keep their names and contents
  (`ottplay-native-<version>.apk` and `.aab`). The Android build sidecar and its
  checksums ship under their own names, because `release-manifest.json` and
  `SHA256SUMS` are the pipeline's own provenance assets.

### Upgrade

Install the APK over an older preview: the package ID, signing certificate and
application data are unchanged, and `versionCode` increases so Android accepts
the update. Sources exported from an older build import as before. An AAB is not
installable directly and is not submitted to Google Play by this pipeline.

### Security

Every candidate is built from a checkout whose `version.properties` matches the
frozen plan, signed with the configured preview identity, and verified after
signing: `apksigner` and `jarsigner -verify -strict` must both report the
expected certificate, and `aapt2` must report the expected application ID,
`versionCode` and `versionName`. Signing material is written to private runner
storage and removed from the runner afterwards. No debug or unsigned package is
ever published, and no release-signed production application is produced here.
