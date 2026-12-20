#!/usr/bin/env python3
"""Build, sign and verify the preview APK/AAB for one frozen release plan.

The release pipeline owns identity, publication and promotion. This script only
turns the applied plan into the two signed artifacts the project has always
shipped, proves their Android identity and signer, and writes the build evidence
the pipeline stages as release assets.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLAN = ROOT / ".release-plan.json"
EVIDENCE = ROOT / ".release-inputs.json"
APPLICATION_ID = "play.ott.foss.nativeapp.preview"
SIGNING_VARIABLES = (
    "OTTPLAY_KEYSTORE",
    "OTTPLAY_STORE_PASSWORD",
    "OTTPLAY_KEY_ALIAS",
    "OTTPLAY_KEY_PASSWORD",
    "OTTPLAY_EXPECTED_CERT_SHA256",
)


def run(*args, capture=False, env=None):
    return subprocess.run(args, cwd=ROOT, env=env, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None).stdout


def git(*args):
    return run("git", *args, capture=True).strip()


def git_status():
    """Porcelain status, unstripped: its first two columns are the status."""
    return run("git", "status", "--porcelain", capture=True)


def release_plan():
    """Read the frozen identity; the channel and version must agree with it."""
    plan = json.loads(PLAN.read_text())
    if plan.get("promotion") != "promote-bytes":
        raise ValueError("Only a promote-bytes plan publishes these artifacts")
    version = plan.get("version")
    if not isinstance(version, str) or not re.fullmatch(
            r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)"
            r"(?:-(?:beta|rc)\.[1-9][0-9]*|-nightly\.[0-9]{14}\.[1-9][0-9]*\.[1-9][0-9]*)?",
            version):
        raise ValueError("Invalid planned release version")
    if plan.get("tag") != "v" + version or plan.get("base_version") != version.split("-")[0]:
        raise ValueError("Planned tag, base and version disagree")
    code = plan.get("build_number")
    if type(code) is not int or not 1 <= code <= 2100000000:
        raise ValueError("Invalid allocated native build number")
    return plan


def version_fields():
    """Read the version inputs the applied plan declared."""
    fields = dict(
        line.split("=", 1)
        for line in (ROOT / "version.properties").read_text().splitlines()
        if line and not line.startswith("#")
    )
    name, code = fields["versionName"], int(fields["versionCode"])
    if not re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", name):
        raise ValueError("version.properties versionName must be numeric X.Y.Z")
    if not 1 <= code <= 2100000000:
        raise ValueError("version.properties versionCode is out of range")
    return name, code


def owned_version_paths():
    """Version inputs the frozen release plan rewrites in the build overlay."""
    policy = json.loads((ROOT / ".release-policy.json").read_text())
    return {item["path"] for item in policy["versioning"]["files"] if "path" in item}


def validate_source():
    """Refuse a checkout that is not the planned commit or carries other edits."""
    owned = owned_version_paths() | {PLAN.name, EVIDENCE.name}
    changed = []
    for line in git_status().splitlines():
        if not line.strip():
            continue
        path = line[3:].split(" -> ")[-1].strip('"')
        if path not in owned:
            changed.append(path)
    if changed:
        raise ValueError("Release requires the frozen-plan overlay alone; changed: " + ", ".join(sorted(changed)))
    if os.environ.get("GITHUB_SHA") and os.environ["GITHUB_SHA"] != git("rev-parse", "HEAD"):
        raise ValueError("Checked-out commit differs from the workflow commit")


def signing_environment(channel):
    """Require the configured preview identity; there is no unsigned fallback."""
    env = os.environ.copy()
    missing = [name for name in SIGNING_VARIABLES if not env.get(name)]
    if missing:
        raise ValueError("Configured preview signing identity is missing: " + ", ".join(missing))
    if not Path(env["OTTPLAY_KEYSTORE"]).is_absolute() or not Path(env["OTTPLAY_KEYSTORE"]).is_file():
        raise ValueError("OTTPLAY_KEYSTORE must be an existing absolute path")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", env["OTTPLAY_EXPECTED_CERT_SHA256"]):
        raise ValueError("Expected certificate must be a 64-character SHA-256 digest without colons")
    env["OTTPLAY_SIGNING_VARIANT"] = "preview"
    return env


def android_sdk():
    root = os.environ.get("ANDROID_HOME") or os.environ.get("ANDROID_SDK_ROOT")
    if not root or not Path(root).is_dir():
        raise ValueError("ANDROID_HOME or ANDROID_SDK_ROOT must point at an Android SDK")
    return Path(root)


def build(env):
    run("./gradlew", "--no-daemon", "--no-configuration-cache",
        ":core:test", ":app:testDebugUnitTest",
        ":app:lintPreview", ":app:assemblePreview", ":app:bundlePreview", env=env)


def verify(env, version_name, version_code):
    """Prove the signer and the Android identity of both signed formats."""
    tools = android_sdk() / "build-tools" / "36.0.0"
    apk = ROOT / "app/build/outputs/apk/preview/app-preview.apk"
    aab = ROOT / "app/build/outputs/bundle/preview/app-preview.aab"
    expected_cert = env["OTTPLAY_EXPECTED_CERT_SHA256"].lower()
    verification = run(str(tools / "apksigner"), "verify", "--verbose", "--print-certs", str(apk), capture=True)
    digests = re.findall(r"Signer #[0-9]+ certificate SHA-256 digest: ([0-9a-fA-F]+)", verification)
    if [digest.lower() for digest in digests] != [expected_cert]:
        raise ValueError("APK signer does not match the configured signing certificate")
    badging = run(str(tools / "aapt2"), "dump", "badging", str(apk), capture=True)
    package = re.search(r"package: name='([^']+)' versionCode='([^']+)' versionName='([^']+)'", badging)
    if not package or package.groups() != (
            APPLICATION_ID, str(version_code), version_name + "-preview"):
        raise ValueError("APK applicationId/version does not match version.properties")
    verification = run("jarsigner", "-J-Duser.language=en", "-verify", "-strict",
                       "-keystore", env["OTTPLAY_KEYSTORE"], "-storepass:env", "OTTPLAY_STORE_PASSWORD",
                       str(aab), capture=True, env=env)
    if "jar verified." not in verification:
        raise ValueError("AAB is not cryptographically verified")
    certificate = run("keytool", "-J-Duser.language=en", "-printcert", "-jarfile", str(aab), capture=True)
    aab_digests = re.findall(r"SHA256: ([0-9A-F:]+)", certificate)
    if not aab_digests or aab_digests[0].replace(":", "").lower() != expected_cert:
        raise ValueError("AAB signer does not match the configured signing certificate")
    return apk, aab


def evidence(plan, version_name, version_code, apk, aab, validated_run):
    """Stage the signed payloads with a sidecar the manifest can verify."""
    tag = plan["tag"]
    out = ROOT / "build/distributions" / tag
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": 2,
        "tag": tag,
        "channel": plan["channel"],
        "applicationId": APPLICATION_ID,
        "versionName": version_name,
        "versionCode": version_code,
        "commit": git("rev-parse", "HEAD"),
        "plan": plan,
        "signingCertificateSha256": os.environ.get("OTTPLAY_EXPECTED_CERT_SHA256", "").lower(),
        "validatedMatrixRun": validated_run,
        "artifacts": [],
    }
    if os.environ.get("GITHUB_ACTIONS") == "true":
        manifest["buildRunId"] = int(os.environ["GITHUB_RUN_ID"])
        manifest["buildRunAttempt"] = int(os.environ["GITHUB_RUN_ATTEMPT"])
    for artifact in (apk, aab):
        destination = out / f"ottplay-native-{tag[1:]}{artifact.suffix}"
        shutil.copyfile(artifact, destination)
        manifest["artifacts"].append({
            "name": destination.name,
            "bytes": destination.stat().st_size,
            "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
        })
    sidecar = out / f"ottplay-native-{tag[1:]}-build.json"
    sidecar.write_text(json.dumps(manifest, indent=2) + "\n")
    names = [item["name"] for item in manifest["artifacts"]] + [sidecar.name]
    (out / f"ottplay-native-{tag[1:]}-build.SHA256SUMS").write_text(
        "".join(f"{hashlib.sha256((out / name).read_bytes()).hexdigest()}  {name}\n" for name in names))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--channel", required=True, choices=("beta", "rc", "stable"))
    args = parser.parse_args()
    validated_run = os.environ.get("OTTPLAY_VALIDATED_MATRIX", "")
    if not re.fullmatch(r"https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/actions/runs/[0-9]+", validated_run):
        raise ValueError("OTTPLAY_VALIDATED_MATRIX must name the qualified matrix run")
    plan = release_plan()
    if plan["channel"] != args.channel:
        raise ValueError("Requested channel differs from the frozen plan")
    plan_version, plan_code = plan["base_version"], plan["build_number"]
    version_name, version_code = version_fields()
    if (version_name, version_code) != (plan_version, plan_code):
        raise ValueError("version.properties does not carry the frozen identity")
    validate_source()
    env = signing_environment(args.channel)
    build(env)
    apk, aab = verify(env, version_name, version_code)
    out = evidence(plan, version_name, version_code, apk, aab, validated_run)
    print(f"Verified signed preview {plan['channel']} APK and AAB: {out}")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, KeyError, OSError, subprocess.CalledProcessError) as error:
        print(f"Release stopped: {error}", file=sys.stderr)
        sys.exit(1)
