"""Tests for helpers/install_acu_report.py with the release site and pip mocked out."""
import hashlib
import io
import json
import platform
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "helpers"))

import install_acu_report as inst  # noqa: E402

WHEEL_BYTES = b"PK\x03\x04 fake wheel"
WHEEL_SHA = hashlib.sha256(WHEEL_BYTES).hexdigest()


def artifact(name, digest=WHEEL_SHA):
    return {"artifactName": name, "artifactUrl": f"https://example.invalid/{name}", "digest": digest}


def index(artifacts):
    return {"data": {"artifacts": artifacts}}


def release_index():
    return index([
        artifact("acu_report-2.2.1-cp312-cp312-manylinux_2_17_x86_64.whl"),
        artifact("acu_report-2.3.0.dev1-cp312-cp312-manylinux_2_17_x86_64.whl"),
        artifact("acu_report-2.2.0-cp312-cp312-macosx_11_0_universal2.whl"),
        artifact("acu_report-2.2.1-cp312-cp312-macosx_11_0_universal2.whl"),
        artifact("acu_report-2.2.1-cp312-cp312-win_amd64.whl"),
    ])


# The wheel the installer must pick on the platform running the tests.
# Linux gets the 2.3.0.dev1 build (newer than the 2.2.1 release); macOS and
# Windows only have 2.2.1 in the fake index.
LATEST_FOR_PLATFORM = {
    "Linux": "2.3.0.dev1",
    "Darwin": "2.2.1",
    "Windows": "2.2.1",
}[platform.system()]
LATEST_WHEEL = next(a["artifactName"] for a in release_index()["data"]["artifacts"]
                    if inst.wheel_version(a["artifactName"]) == LATEST_FOR_PLATFORM
                    and ({"Linux": "manylinux", "Darwin": "macosx", "Windows": "win_amd64"}[platform.system()]
                         in a["artifactName"]))


class FakeResponse(io.BytesIO):
    """BytesIO with the context-manager protocol `urlopen` responses support."""

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class VersionHelpers(unittest.TestCase):
    def test_version_key_orders_patch_then_dev_builds(self):
        key = inst.version_key
        self.assertLess(key("2.2.0.dev3"), key("2.2.0.dev9"))
        self.assertLess(key("2.2.0.dev9"), key("2.2.0"))
        self.assertLess(key("2.2.0"), key("2.3.0.dev1"))
        self.assertLess(key("2.9.9"), key("2.10.0"))

    def test_wheel_version_extracts_version_from_wheel_name(self):
        name = "acu_report-2.3.0.dev1-cp312-cp312-manylinux_2_17_x86_64.whl"
        self.assertEqual(inst.wheel_version(name), "2.3.0.dev1")


class InstallerFlow(unittest.TestCase):
    def run_installer(self, index_json=None, wheel=WHEEL_BYTES,
                      local_versions=None, extra_args=(), raise_on_get=None, pip_returncode=0):
        """Run main() offline. Returns (exit_code, pip_calls).

        `local_versions` is the sequence probe_local() returns: once before the
        install (what a fresh python imports now) and once after it.
        """
        if local_versions is None:
            local_versions = [("", ""), (LATEST_FOR_PLATFORM, "/site-packages/acu_report")]
        def fake_urlopen(url, *args, **kwargs):
            if raise_on_get is not None:
                raise raise_on_get
            if url == inst.RELEASE_URL:
                payload = index_json if isinstance(index_json, bytes) else json.dumps(index_json or release_index())
                return FakeResponse(payload.encode())
            return FakeResponse(wheel)

        pip_calls = []

        def fake_run(cmd, *args, **kwargs):
            pip_calls.append(cmd)
            return mock.Mock(returncode=pip_returncode)

        with mock.patch.object(inst.urllib.request, "urlopen", fake_urlopen), \
                mock.patch.object(inst, "probe_local", side_effect=list(local_versions)), \
                mock.patch.object(inst.subprocess, "run", fake_run), \
                mock.patch.object(inst, "FORCE", "--force" in extra_args), \
                mock.patch("sys.stdout", new_callable=io.StringIO), \
                mock.patch("sys.stderr", new_callable=io.StringIO):
            code = inst.main()
        return code, pip_calls

    def test_platform_wheel_is_chosen_and_pip_installed(self):
        code, pip_calls = self.run_installer()
        self.assertEqual(code, 0)
        self.assertEqual(len(pip_calls), 1)
        wheel = pip_calls[0][-1]
        self.assertTrue(wheel.endswith(LATEST_WHEEL), wheel)
        self.assertIn("--upgrade", pip_calls[0])

    def test_dev_build_outranks_older_release(self):
        # 2.3.0.dev1 is a pre-release of 2.3.0 but still newer than the 2.2.1 release.
        if platform.system() != "Linux":
            self.skipTest("the fake index only has a dev build for manylinux")
        code, pip_calls = self.run_installer()
        self.assertEqual(code, 0)
        self.assertTrue(pip_calls[0][-1].endswith("acu_report-2.3.0.dev1-cp312-cp312-manylinux_2_17_x86_64.whl"))

    def test_already_latest_skips_download(self):
        code, pip_calls = self.run_installer(local_versions=[(LATEST_FOR_PLATFORM, "/site-packages/acu_report")])
        self.assertEqual(code, 0)
        self.assertEqual(pip_calls, [])

    def test_force_reinstalls_even_when_latest(self):
        code, pip_calls = self.run_installer(
            local_versions=[(LATEST_FOR_PLATFORM, "/x"), (LATEST_FOR_PLATFORM, "/x")], extra_args=["--force"])
        self.assertEqual(code, 0)
        self.assertEqual(len(pip_calls), 1)
        self.assertIn("--force-reinstall", pip_calls[0])

    def test_unreachable_site_exits_3_without_pip(self):
        code, pip_calls = self.run_installer(raise_on_get=urllib.error.URLError("no route"))
        self.assertEqual(code, 3)
        self.assertEqual(pip_calls, [])

    def test_no_matching_wheel_exits_1(self):
        other = "win_amd64" if platform.system() != "Windows" else "manylinux"
        code, pip_calls = self.run_installer(index_json=index([
            artifact(f"acu_report-2.2.1-cp312-cp312-{other}.whl")]))
        self.assertEqual(code, 1)
        self.assertEqual(pip_calls, [])

    def test_digest_mismatch_exits_1_without_pip(self):
        code, pip_calls = self.run_installer(index_json=index([
            artifact(LATEST_WHEEL, digest="0" * 64)]))
        self.assertEqual(code, 1)
        self.assertEqual(pip_calls, [])

    def test_pip_failure_exits_1(self):
        code, pip_calls = self.run_installer(pip_returncode=1)
        self.assertEqual(code, 1)
        self.assertEqual(len(pip_calls), 1)


if __name__ == "__main__":
    unittest.main()
