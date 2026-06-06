#!/usr/bin/env python3
"""Pre-flight dependency checker for Reverse Engineering Agent.
Run: python preflight.py
"""
import os
import shutil
import subprocess
import sys


def check(name, cmd, required=True, fix="") -> bool:
    """Run a check and report status. Returns True if pass (or optional fail)."""
    try:
        subprocess.run(cmd, shell=True, capture_output=True, timeout=10, check=True)
        print(f"  [OK] {name}")
        return True
    except Exception:
        tag = "[REQUIRED]" if required else "[OPTIONAL]"
        print(f"  [MISSING] {name} {tag}")
        if fix:
            print(f"         Fix: {fix}")
        return not required  # True for optional fails, False for required fails


def main():
    print("=" * 48)
    print("  Reverse Agent - Environment Check")
    print("=" * 48)
    print()

    failed = 0

    # Python version (check directly, not via subprocess)
    print("Python packages:")
    if sys.version_info >= (3, 12):
        print(f"  [OK] Python {sys.version}")
    else:
        print(f"  [MISSING] Python 3.12+ (current: {sys.version}) [REQUIRED]")
        failed += 1

    if not check("mitmproxy", f'"{sys.executable}" -c "import mitmproxy"'):
        failed += 1
    if not check("click", f'"{sys.executable}" -c "import click"'):
        failed += 1
    if not check("Jinja2", f'"{sys.executable}" -c "import jinja2"'):
        failed += 1
    if not check("pycryptodome", f'"{sys.executable}" -c "from Crypto.Cipher import AES"',
                 fix="pip install pycryptodome"):
        failed += 1

    print()
    print("External tools:")
    if not check("adb", "adb version", fix="Download Android SDK Platform Tools"):
        failed += 1
    check("jadx", "jadx --version", required=False,
          fix="winget install jadx or https://github.com/skylot/jadx/releases")
    check("frida", "frida --version", required=False,
          fix="pip install frida-tools")

    print()
    free_gb = shutil.disk_usage(".").free / (1024 ** 3)
    if free_gb < 2:
        print(f"  [MISSING] Disk space: {free_gb:.1f} GB (need >= 2 GB) [REQUIRED]")
        failed += 1
    else:
        print(f"  [OK] Disk space: {free_gb:.1f} GB")

    # Python encoding check
    print()
    print("Host environment:")
    encoding = sys.stdout.encoding or sys.getdefaultencoding()
    if encoding.lower() in ("gbk", "cp936", "cp1252"):
        print(f"  [WARN] Python stdout encoding: {encoding} — emoji/中文 will crash")
        print(f"         Fix: sys.stdout.reconfigure(encoding='utf-8') or write to file")
    else:
        print(f"  [OK] Python encoding: {encoding}")

    # mitmproxy binary
    if shutil.which("mitmdump") or shutil.which("mitmproxy"):
        print("  [OK] mitmproxy binary found")
    else:
        print("  [WARN] mitmproxy binary not in PATH — pip install mitmproxy")

    # Frida binary
    if shutil.which("frida") or shutil.which("frida.exe"):
        print("  [OK] frida binary found")
    else:
        print("  [WARN] frida CLI not in PATH — use full path or pip install frida-tools")

    # Device checks (optional — require adb + connected device)
    print()
    print("Device environment (if available):")
    try:
        r = subprocess.run("adb devices", shell=True, capture_output=True, text=True, timeout=5)
        devices = [l for l in r.stdout.split('\n') if '\tdevice' in l]
        if devices:
            serial = devices[0].split('\t')[0]
            print(f"  [OK] Device connected: {serial}")

            # ABI check
            r2 = subprocess.run(f"adb -s {serial} shell getprop ro.product.cpu.abi",
                                shell=True, capture_output=True, text=True, timeout=5)
            abi = r2.stdout.strip()
            print(f"  [INFO] Device ABI: {abi}")

            # Android version
            r2 = subprocess.run(f"adb -s {serial} shell getprop ro.build.version.release",
                                shell=True, capture_output=True, text=True, timeout=5)
            android_ver = r2.stdout.strip()
            print(f"  [INFO] Android version: {android_ver}")

            # x86_64 compatibility warning
            if "x86_64" in abi and android_ver >= "12":
                print("  [WARN] x86_64 + Android 12+ → frida 17.x Java bridge broken")
                print("         Use frida-server 16.5.9 or hluda-server")

            # Root check
            r2 = subprocess.run(f"adb -s {serial} shell whoami",
                                shell=True, capture_output=True, text=True, timeout=5)
            if "root" in r2.stdout:
                print("  [OK] adb root available")
            else:
                print("  [INFO] Not root — some operations may fail")

            # Magisk check
            r2 = subprocess.run(f"adb -s {serial} shell magisk -c 2>/dev/null",
                                shell=True, capture_output=True, text=True, timeout=5)
            if r2.returncode == 0 and r2.stdout.strip():
                print(f"  [OK] Magisk: {r2.stdout.strip()}")
            else:
                print("  [INFO] Magisk not detected")

            # Zygisk check
            r2 = subprocess.run(f"adb -s {serial} shell \"ls /data/adb/modules/ 2>/dev/null | grep -i zygisk\"",
                                shell=True, capture_output=True, text=True, timeout=5)
            if r2.stdout.strip():
                print(f"  [OK] Zygisk module: {r2.stdout.strip()}")
            else:
                print("  [INFO] Zygisk module not found")

            # Frida Java bridge smoketest (if frida binary available)
            if shutil.which("frida") or shutil.which("frida.exe"):
                print("  [INFO] Frida Java bridge smoketest: skip (needs target app)")
        else:
            print("  [INFO] No device connected — skip device checks")
    except Exception as e:
        print(f"  [INFO] Device check skipped: {e}")

    print()
    if failed > 0:
        print(f"[FAIL] {failed} required dependencies missing. Fix and re-run.")
        sys.exit(1)
    else:
        print("[OK] All required dependencies satisfied!")
        print()
        print("To start:")
        print("  cd reverse-skills")
        print("  claude")
        print('  Then type: "Reverse engineer this APK: /path/to/app.apk"')


if __name__ == "__main__":
    main()
