"""Contracts for the signed-build adapter that the release pipeline calls.

The pipeline owns identity, publication and promotion; these tests cover only
what this repository still asserts itself: the frozen plan agrees with
`version.properties`, publication has exact-commit device evidence, the release
checkout carries nothing but the plan overlay, and the configured signing
identity is required.
"""
import importlib.util
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[2]


def load(name, relative):
    spec = importlib.util.spec_from_file_location(name, ROOT / relative)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


release = load("build_release", "scripts/build-release.py")
matrix = load("release_matrix", "scripts/release-matrix.py")
REQUIRED = ["Unit tests, lint and APKs", "Instrumented tests · phone-api35",
            "Instrumented tests · androidtv-api36"]


class PlanTest(unittest.TestCase):
    def plan(self):
        return {"schema_version": 1, "base_version": "0.3.0", "version": "0.3.0-rc.2",
                "channel": "rc", "sequence": 2, "tag": "v0.3.0-rc.2", "source_sha": "a" * 40,
                "build_number": 17, "policy_sha256": "0" * 64, "promotion": "promote-bytes"}

    def read(self, value):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "plan.json"
            path.write_text(json.dumps(value))
            with patch.object(release, "PLAN", path):
                return release.release_plan()

    def test_frozen_plan_carries_the_release_identity(self):
        self.assertEqual(self.read(self.plan())["build_number"], 17)

    def test_plan_must_be_promotable_and_numeric(self):
        for change in (
            lambda plan: plan.update({"promotion": "final-build"}),
            lambda plan: plan.update({"version": "0.3.0-rc.x"}),
            lambda plan: plan.update({"version": "v0.3.0"}),
            lambda plan: plan.update({"build_number": 0}),
            lambda plan: plan.update({"build_number": True}),
            lambda plan: plan.update({"build_number": "17"}),
            lambda plan: plan.update({"build_number": None}),
        ):
            plan = self.plan()
            change(plan)
            with self.subTest(plan=plan), self.assertRaises(ValueError):
                self.read(plan)


class VersionFieldTest(unittest.TestCase):
    def read(self, content):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "version.properties"
            path.write_text(content)
            with patch.object(release, "ROOT", Path(directory)):
                return release.version_fields()

    def test_owned_fields_are_read_as_the_applied_identity(self):
        self.assertEqual(self.read("versionName=0.3.0\nversionCode=17\n"), ("0.3.0", 17))

    def test_malformed_fields_are_refused(self):
        for content in ("versionName=0.3\nversionCode=17\n",
                        "versionName=0.3.0-beta.1\nversionCode=17\n",
                        "versionName=0.3.0\nversionCode=0\n",
                        "versionName=0.3.0\nversionCode=no\n"):
            with self.subTest(content=content), self.assertRaises((ValueError, KeyError)):
                self.read(content)


class SourceTest(unittest.TestCase):
    OWNED = '{"versioning": {"files": [{"path": "version.properties"}]}}'

    def check(self, status, head="b" * 40, sha="b" * 40):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / ".release-policy.json").write_text(self.OWNED)
            outputs = {"rev-parse HEAD": head}
            environment = {"GITHUB_SHA": sha} if sha else {}
            with patch.object(release, "ROOT", root), \
                    patch.object(release, "git_status", return_value=status), \
                    patch.object(release, "git", side_effect=lambda *args: outputs[" ".join(args)]), \
                    patch.dict(os.environ, environment, clear=True):
                release.validate_source()

    def test_the_plan_overlay_is_the_only_allowed_change(self):
        self.check(" M version.properties\n")
        self.check(" M version.properties\n?? .release-plan.json\n?? .release-inputs.json\n")

    def test_the_first_status_line_is_read_with_its_status_columns(self):
        """The status column of line one carries a leading space, and it is load-bearing."""
        self.check(" M version.properties\n")
        with self.assertRaisesRegex(ValueError, "changed: app/src/main/App.kt"):
            self.check(" M app/src/main/App.kt\n")

    def test_any_other_change_or_commit_is_refused(self):
        with self.assertRaisesRegex(ValueError, "frozen-plan overlay alone"):
            self.check(" M version.properties\n M app/src/main/App.kt\n")
        with self.assertRaisesRegex(ValueError, "frozen-plan overlay alone"):
            self.check("?? scratch.txt\n")
        with self.assertRaisesRegex(ValueError, "differs from the workflow commit"):
            self.check("", head="b" * 40, sha="c" * 40)


class SigningTest(unittest.TestCase):
    def test_missing_or_malformed_identity_is_refused(self):
        with tempfile.TemporaryDirectory() as directory:
            keystore = Path(directory) / "signing.keystore"
            keystore.write_bytes(b"x")
            good = {"OTTPLAY_KEYSTORE": str(keystore), "OTTPLAY_STORE_PASSWORD": "s",
                    "OTTPLAY_KEY_ALIAS": "a", "OTTPLAY_KEY_PASSWORD": "p",
                    "OTTPLAY_EXPECTED_CERT_SHA256": "d" * 64}
            with patch.dict(os.environ, good, clear=True):
                self.assertEqual(release.signing_environment("rc")["OTTPLAY_SIGNING_VARIANT"], "preview")
            for change in ({"OTTPLAY_EXPECTED_CERT_SHA256": "D:" * 20},
                           {"OTTPLAY_KEYSTORE": "signing.keystore"},
                           {"OTTPLAY_KEYSTORE": "/nonexistent/signing.keystore"},
                           {"OTTPLAY_KEY_PASSWORD": ""}):
                environment = dict(good)
                environment.update(change)
                with self.subTest(change=change), patch.dict(os.environ, environment, clear=True), \
                        self.assertRaises(ValueError):
                    release.signing_environment("rc")


class MatrixEvidenceTest(unittest.TestCase):
    def api(self, runs, jobs):
        def read(path):
            return {"workflow_runs": runs} if "/runs?" in path else {"jobs": jobs}
        return read

    def resolved(self, runs, jobs):
        with patch.object(matrix, "gh", side_effect=self.api(runs, jobs)):
            return matrix.matrix_run("example/app", "b" * 40)

    def test_every_leg_must_be_successful(self):
        runs = [{"id": 1, "event": "push", "html_url": "https://github.com/example/app/actions/runs/1"}]
        jobs = [{"name": name, "conclusion": "success"} for name in REQUIRED]
        self.assertEqual(self.resolved(runs, jobs), "https://github.com/example/app/actions/runs/1")

    def test_a_host_only_or_failed_device_run_cannot_authorize(self):
        runs = [{"id": 1, "event": "push", "html_url": "https://github.com/example/app/actions/runs/1"}]
        for job in ({"name": REQUIRED[1], "conclusion": "failure"},
                    {"name": REQUIRED[2], "conclusion": "skipped"},
                    {"name": REQUIRED[2], "conclusion": "cancelled"}):
            jobs = [{"name": REQUIRED[0], "conclusion": "success"}, job]
            with self.subTest(job=job):
                self.assertIsNone(self.resolved(runs, jobs))

    def test_pull_request_or_merge_group_runs_are_not_release_evidence(self):
        runs = [{"id": 1, "event": "pull_request", "html_url": "https://github.com/example/app/actions/runs/1"},
                {"id": 2, "event": "merge_group", "html_url": "https://github.com/example/app/actions/runs/2"}]
        jobs = [{"name": name, "conclusion": "success"} for name in REQUIRED]
        self.assertIsNone(self.resolved(runs, jobs))


class EvidenceTest(unittest.TestCase):
    def test_signed_payloads_keep_names_and_carry_their_checksums(self):
        plan = {"tag": "v0.3.0-rc.2", "channel": "rc", "build_number": 17,
                "base_version": "0.3.0", "version": "0.3.0-rc.2"}
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            apk, aab = root / "app-preview.apk", root / "app-preview.aab"
            apk.write_bytes(b"apk")
            aab.write_bytes(b"aab")
            environment = {"OTTPLAY_EXPECTED_CERT_SHA256": "e" * 64}
            with patch.object(release, "ROOT", root), patch.object(release, "git", return_value="c" * 40), \
                    patch.dict(os.environ, environment, clear=True):
                out = release.evidence(plan, "0.3.0", 17, apk, aab, "https://example.invalid/run")
                names = sorted(path.name for path in out.iterdir())
                self.assertEqual(names, ["ottplay-native-0.3.0-rc.2-build.SHA256SUMS",
                                         "ottplay-native-0.3.0-rc.2-build.json",
                                         "ottplay-native-0.3.0-rc.2.aab",
                                         "ottplay-native-0.3.0-rc.2.apk"])
                manifest = json.loads((out / "ottplay-native-0.3.0-rc.2-build.json").read_text())
                self.assertEqual(manifest["applicationId"], "play.ott.foss.nativeapp.preview")
                self.assertEqual(manifest["versionCode"], 17)
                self.assertEqual([item["name"] for item in manifest["artifacts"]],
                                 ["ottplay-native-0.3.0-rc.2.apk", "ottplay-native-0.3.0-rc.2.aab"])
                sums = (out / "ottplay-native-0.3.0-rc.2-build.SHA256SUMS").read_text().splitlines()
                self.assertEqual(len(sums), 3)


if __name__ == "__main__":
    unittest.main()
