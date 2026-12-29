#!/usr/bin/env python3
"""install_acu_report.py — install or update `acu_report` from the official release site.

Cross-platform (Windows / macOS / Linux): pure stdlib — no bash, no curl needed.

What it does:
  1. Detect the current OS/arch → wheel platform tag
  2. Query the release index for the latest release and its wheels
  3. Compare against the currently importable acu_report (via acu_report.version())
  4. Download + pip-install the matching wheel when newer (or not installed)
  5. Verify the install; detect PYTHONPATH shadowing by an SDK copy

Exit codes:
  0 — success (installed / updated / already latest)
  1 — unexpected error (no matching wheel, digest mismatch, pip failure, etc.)
  2 — reserved for CLI usage errors (unused: this script ignores unknown args)
  3 — release site unreachable → fall back to the SDK extras/python paths
  4 — installed but shadowed by PYTHONPATH → apply the printed fix, then retry

Usage:
  python3 helpers/install_acu_report.py [--force]     # Windows: python ...
    --force   reinstall the latest wheel even if versions match
"""

import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request

RELEASE_URL = "https://developer.t-head.cn/api/developer/artifact/TOOLS/acu_report/latest"
PY = sys.executable
FORCE = "--force" in sys.argv[1:]


def version_key(v):
    """Sort key for 'X.Y.Z' and 'X.Y.Z.devN' — a release outranks its dev builds (PEP 440)."""
    main, _, dev = v.partition(".dev")
    nums = [int(x) for x in main.split(".") if x.isdigit()]
    nums += [0] * (3 - len(nums))
    return nums, int(dev) if dev.isdigit() else 1 << 30


def wheel_version(fname):
    return re.match(r"acu_report-([^-]+)-", fname).group(1)


def probe_local():
    """(version, file) of the acu_report a FRESH python process would import; ('', '') if none."""
    code = (
        "import acu_report;"
        "v = getattr(acu_report, 'version', None);"
        "print(v() if v else '0.0.0');"
        "print(acu_report.__file__)"
    )
    r = subprocess.run([PY, "-c", code], capture_output=True, text=True)
    if r.returncode != 0:
        return "", ""
    lines = r.stdout.strip().splitlines()
    return (lines[0] if lines else ""), (lines[1] if len(lines) > 1 else "")


def unreachable():
    print(f"UNREACHABLE: cannot reach {RELEASE_URL}")
    print(">> NEXT ACTION: fall back to the SDK copies instead:")
    print("   bash:        export PYTHONPATH=$PYTHONPATH:$PPU_SDK/asight/extras/python/")
    print("                export PYTHONPATH=$PYTHONPATH:$ASIGHT_HOME/extras/python/")
    print('   PowerShell:  $env:PYTHONPATH = "$env:PYTHONPATH;<sdk>\\asight\\extras\\python"')
    return 3


def main():
    # --- 1. Platform tag ---
    os_name = platform.system()
    plat_re = {"Darwin": "macosx", "Linux": "manylinux", "Windows": "win_amd64"}.get(os_name)
    if not plat_re:
        print(f"ERROR: unsupported OS: {os_name}", file=sys.stderr)
        return 1
    # macOS wheels are universal2 (arch-agnostic); Linux wheels are arch-specific
    arch = ""
    if os_name == "Linux":
        arch = platform.machine().lower()
        arch = {"amd64": "x86_64", "x64": "x86_64"}.get(arch, arch)
    plat_desc = plat_re + ("/" + arch if arch else "")

    # --- 2. Query the release index ---
    print(f">> Querying {RELEASE_URL}")
    try:
        with urllib.request.urlopen(RELEASE_URL, timeout=15) as resp:
            index = json.load(resp)
        artifacts = index["data"]["artifacts"]
    except Exception:
        return unreachable()
    all_wheels = [a["artifactName"] for a in artifacts]
    wheels = [a for a in artifacts if plat_re in a["artifactName"] and (not arch or arch in a["artifactName"])]
    if not wheels:
        print(f"ERROR: no wheel matches platform '{plat_desc}'. Available:", file=sys.stderr)
        for w in all_wheels:
            print(f"  {w}", file=sys.stderr)
        return 1

    # --- 3. Pick the latest version ---
    latest = max(wheels, key=lambda a: version_key(wheel_version(a["artifactName"])))
    latest_file = latest["artifactName"]
    latest_ver = wheel_version(latest_file)
    print(f">> Latest wheel for this platform: {latest_file} (version {latest_ver})")

    # --- 4. Currently importable version ---
    local_ver, local_path = probe_local()
    if local_ver and not FORCE and version_key(local_ver) >= version_key(latest_ver):
        print(f">> Installed acu_report {local_ver} is already the latest ({local_path})")
        print(">> NEXT ACTION: re-run your analysis in a fresh python process.")
        return 0
    if local_ver:
        print(f">> Update available: {local_ver} -> {latest_ver}")
    else:
        print(f">> acu_report not importable{' (--force)' if FORCE else ''} — installing {latest_ver}")

    # --- 5. Download + install ---
    with tempfile.TemporaryDirectory() as td:
        dest = os.path.join(td, latest_file)
        print(f">> Downloading {latest_file} ...")
        try:
            with urllib.request.urlopen(latest["artifactUrl"], timeout=120) as resp, open(dest, "wb") as f:
                shutil.copyfileobj(resp, f)
        except Exception:
            return unreachable()
        with open(dest, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        if latest.get("digest") and digest != latest["digest"]:
            print(f"ERROR: digest mismatch for {latest_file} — the download is corrupt, retry.", file=sys.stderr)
            return 1
        cmd = [PY, "-m", "pip", "install", "--upgrade"]
        if FORCE:
            cmd.append("--force-reinstall")
        cmd.append(dest)
        print(f">> Installing {latest_file} ...")
        if subprocess.run(cmd).returncode != 0:
            print("ERROR: pip install failed. If this Python is externally managed (PEP 668),", file=sys.stderr)
            print("use a venv, or retry with: python -m pip install --user <wheel>", file=sys.stderr)
            return 1

    # --- 6. Verify + PYTHONPATH shadow check ---
    new_ver, new_path = probe_local()
    if not new_ver:
        print("ERROR: acu_report still not importable after install.", file=sys.stderr)
        return 1
    print(f">> Loaded after install: {new_ver} {new_path}")
    if "extras/python" in new_path.replace("\\", "/"):
        sep = ";" if os_name == "Windows" else ":"
        kept = [e for e in os.environ.get("PYTHONPATH", "").split(sep)
                if e and "extras/python" not in e.replace("\\", "/")]
        print("WARNING: PYTHONPATH shadows the wheel — the stale SDK copy still wins.")
        print(">> NEXT ACTION: remove the SDK entry from PYTHONPATH, then re-run in a fresh process.")
        print(f">> New PYTHONPATH value (set it in your shell): {sep.join(kept)}")
        return 4
    print(f">> SUCCESS: acu_report {latest_ver} active.")
    print(">> NEXT ACTION: re-run your analysis in a fresh python process (already-running processes keep the old module).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
