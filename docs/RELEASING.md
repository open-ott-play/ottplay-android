# Signed builds and publication

The version lives in `version.properties`, which the release pipeline owns:
`versionName` is the released base and `versionCode` is the candidate's allocated
build number, so a release never begins with a hand-edited counter.

Releases are cut by the estate's release pipeline, not by a derived tag.
`.github/workflows/release-pipeline.yml` is generated from `.release-policy.json`
and takes a `channel` input:

1. `beta` builds a candidate prerelease `vX.Y.Z-beta.N` from `main`.
2. `rc` builds a candidate prerelease `vX.Y.Z-rc.N` from the same source and runs
   the fuzzing campaign the RC gate declares.
3. `stable` promotes one checked `vX.Y.Z-rc.N` to `vX.Y.Z`, copying its verified
   bytes without rebuilding.

Every candidate is built from a frozen version plan, signed with the one
configured preview identity, and verified after signing. All channels use one
Android application ID and certificate: the preview application
`play.ott.foss.nativeapp.preview`. Stable installs over an older preview and keeps
its data because the package ID and certificate are unchanged and `versionCode`
increases. A separately signed production application
(`play.ott.foss.nativeapp`) is not part of this pipeline, has never been
published, and has no configured signing identity.

Publication requires the exact commit's host, phone API 35 and Android TV API 36
jobs. `scripts/release-matrix.py` reads that evidence from the integration runs
and refuses without it; a green host job alone never authorizes a release.

## HTTPS certificate compatibility

The source now rejects an HTTPS origin before sending an HTTP request when
any certificate in its verified chain uses an undersized or unsupported key.
This also applies to HTTPS sources in the Full distribution. Existing servers
with weak leaf, intermediate or root keys must renew the affected chain using
supported keys; disabling hostname/CA validation or switching to plaintext is
not a safe workaround. See the [certificate policy and validation scope](security-design.md#https-certificate-key-policy).
The recorded source for preview.5 already includes this certificate-key policy.
Later changes on `main` still require their own qualification and a new release;
the existing preview assets and version metadata are not rewritten.

## Changes delivered in preview code 6

- Preserve semantic audio and subtitle preferences across streams instead of
  binding them only to transient track indexes.
- Update the vendored shared-core package and remove Android compiler warnings
  while retaining the existing preview signing identity and application ID.
- Refresh the project assessment and SDK evidence. Existing published preview.5
  artifacts keep their original source and validation records.

## Changes prepared for preview code 7

- Update Kotlin plugins together to 2.4.21 and group future updates.
- Keep CodeQL actions on one compatible version and group future updates.
- Refresh the verified shared-core receipt and declare repository code owners.

The next preview uses version code 7 and can update a preview installation signed
with the established certificate. Publication still requires successful host,
phone and Android TV checks on the exact release commit. Production signing and
store submission remain separate; preview artifacts are not production packages.

## Stable preview certificate

Preview signing and the five `PREVIEW_SIGNING_*` secrets are configured for `open-ott-play/ottplay-android` with the owner's explicit consent. The public certificate SHA-256 is `2021e3c927fff7c42daf395beacbf0ef738c6d878a827091afb48ddaa32c4dd8`.

The current stable release, promoted from preview.6, has `release-manifest.json` and `SHA256SUMS` assets identifying commit `a2089cd1dc0af427458c6313e7f825c8a35d37d5`, package `play.ott.foss.nativeapp.preview`, version `0.2.1-preview`, and `versionCode=6`. Use those assets when verifying its APK or AAB. A future publication must increase the code beyond 6; do not reuse the published tag.

The [historical release report](validation/native-0.2-preview-release-results.json) records the source build ID, APK/AAB signatures and checksums for [v0.2.0-preview.2](https://github.com/open-ott-play/ottplay-android/releases/tag/v0.2.0-preview.2).

`scripts/configure-preview-signing.py` creates a **preview-only** RSA key and stores the keystore and password JSON outside the repository with permissions `0600`. Repeated calls reuse the existing key and check its fingerprint; an incomplete file pair causes an error instead of silent key rotation. The Android SDK debug key is not used. Creating the key and uploading it to GitHub require the owner's explicit authorization.

```bash
python3 scripts/configure-preview-signing.py \
  --keystore "$HOME/.android/ottplay-native-preview.keystore" \
  --credentials "$HOME/.android/ottplay-native-preview-signing.json" \
  --repository open-ott-play/ottplay-android
```

With `--repository`, the script passes values to `gh secret set` through stdin. Console output contains only backup paths and the public certificate SHA-256. Do not put the private key, passwords or credentials JSON in Git, artifacts, messages or logs. Keep a protected backup outside this computer: losing the key prevents updates to the installed preview.

Five repository secrets are required with the `PREVIEW_SIGNING_` prefix: `KEYSTORE_BASE64`, `STORE_PASSWORD`, `KEY_ALIAS`, `KEY_PASSWORD`, `CERT_SHA256`. Production uses the same five suffixes with the `RELEASE_SIGNING_` prefix. SHA-256 is 64 hexadecimal characters without colons.

## Upload identity

This section applies only to the separate production application. It is not
needed for preview → stable updates of the existing preview installation.

For an existing Play app, retain its registered upload key or complete Google's upload-key reset procedure. Never create an unrelated replacement and assume it can update that app. `scripts/configure-upload-signing.py` validates an owner-only keystore/credentials pair, its expected certificate and access to the private key. Debug and preview identities are rejected.

Only after the owner confirms that a new upload identity is appropriate:

```bash
python3 scripts/configure-upload-signing.py \
  --keystore "$HOME/.android/ottplay-native-upload.p12" \
  --credentials "$HOME/.android/ottplay-native-upload-signing.json" \
  --create-new \
  --repository open-ott-play/ottplay-android
```

Omit `--create-new` to validate and reuse an existing pair. Omit `--repository` for local validation only. The script refuses to replace any existing release secret and never prints passwords or key material. Keep protected off-device backups. Creating/configuring an upload key does not enroll Play App Signing or submit an app.

## Languages and reviewer captures

The current source includes all 20 OTT-play FOSS interface languages, follows Android language preferences and falls back to English. The manual picker is under **More / Settings → Language**; **System default** clears the app override. AAB language splitting is disabled so a user can switch to any supported language offline after installation.

Run `python3 scripts/validate-localization.py` to check resource completeness, format arguments and picker/locale agreement. This structural check does not establish translation quality or device behavior.

Before recording reviewer steps or screenshots, select the intended app language explicitly and record it with the candidate's commit and artifact hash. The English walkthrough in [PLAY-CONSOLE-SUBMISSION.md](PLAY-CONSOLE-SUBMISSION.md) uses the current resource labels. Compose instrumentation should use the stable tags `open-settings`, `settings-language`, `language-list` and `language-<tag>` (including `language-system` and `language-he`) rather than Russian or English display text. Existing recordings and validation reports keep their original build and language provenance; they do not validate the new language picker.

## Local builds

Use JDK 17, Android SDK `platforms;android-37.0` and `build-tools;36.0.0`. The Wrapper pins Gradle and verifies the distribution SHA-256.

```bash
python3 scripts/release.py build --channel preview \
  --credentials "$HOME/.android/ottplay-native-preview-signing.json"
```

For an existing production key, securely set `OTTPLAY_KEYSTORE` (an absolute path), `OTTPLAY_STORE_PASSWORD`, `OTTPLAY_KEY_ALIAS`, `OTTPLAY_KEY_PASSWORD` and `OTTPLAY_EXPECTED_CERT_SHA256`, then run `python3 scripts/release.py build --channel production`. Passwords are not passed as process arguments. A JSON file with these field names and permissions `0600` is also accepted through `--credentials`.

The command runs core/app unit tests, lint for the selected variant, and `assemblePreview`/`bundlePreview` or `assembleRelease`/`bundleRelease`. It verifies the APK with `apksigner`, compares its signer with the expected certificate, checks the APK package ID/versionCode/versionName with `aapt2`, then verifies the AAB with `jarsigner -verify -strict` and checks its certificate fingerprint. Any failure stops the release. Ordinary host CI may still build an unsigned release to check compilation; that is not a publishable artifact for this channel.

Output is written to `build/distributions/<tag>/`: signed `.apk` and `.aab` files, a `release-manifest.json` containing the commit/package/version/fingerprint/sizes/hashes, and `SHA256SUMS`. Install the APK with `adb install -r <apk>`; an AAB cannot be installed directly. Check a downloaded set with `shasum -a 256 -c SHA256SUMS` on macOS or `sha256sum -c SHA256SUMS` on Linux.

## Releasing through GitHub Actions

The normal delivery path is **beta → rc → stable**, dispatched from the Actions
tab (`Release pipeline`) or from the local CLI:

```bash
python3 scripts/release.py beta --version 0.3.0
python3 scripts/release.py rc   --version 0.3.0
python3 scripts/release.py stable --rc v0.3.0-rc.1
```

1. Push the reviewed source and CHANGELOG section to `main`. **Android native**
   runs host, phone API 35 and Android TV API 36 jobs on pushes to `main` and
   merge-queue commits, except for proven documentation-only changes. Ordinary PR
   updates run the host gate without the emulator matrix.
2. Dispatch `beta`. The pipeline runs the quality gate, freezes the plan, builds
   and signs the APK/AAB, and publishes the prerelease with the pipeline's own
   manifest, checksums and provenance.
3. Dispatch `rc` for the tested base. The RC additionally runs the fuzzing
   campaign declared in `.github/fuzz.json`.
4. Dispatch `stable` with `rc_tag` set to the accepted RC. The promotion verifies
   the RC's evidence and every payload checksum, then publishes `vX.Y.Z` from the
   same bytes. Nothing is rebuilt, so the tested APK and AAB are the released
   ones.

Signing material is decoded only into private runner storage and removed in an
`always()` step; the build job has read-only repository access. The release body
comes from `CHANGELOG.md`, whose section for the released base version must
include `### Upgrade` and `### Security` guidance.

Install the APK with `adb install -r <apk>`. An AAB is not installable directly.
Signing an APK and AAB does not publish them to Google Play: store policies, Play
Console, ownership of the production identity and physical-device validation
remain separate steps. See [Android app signing](https://developer.android.com/studio/publish/app-signing).

Release tooling checks: `python3 -m unittest discover -s scripts/tests`,
`python3 scripts/workflow_contracts.py` and
`python3 -m unittest discover -s .github/release-tests -p 'test_*.py'`. They cover
the frozen-plan identity, refused signing configurations, the required device
matrix, the staged asset set and the pipeline contracts.
