"""APK analysis tools — unpack, detect packer, decompile, manifest, string search."""
import json
import os
import re
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree


def apk_unpack(apk_path: str, output_dir: str) -> dict:
    """Unpack an APK (ZIP format) and return file tree summary."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    file_list = []
    with zipfile.ZipFile(apk_path, 'r') as zf:
        for name in zf.namelist():
            zf.extract(name, output)
            file_list.append(name)

    # Summarize by directory
    dirs = {}
    for f in file_list:
        top = f.split('/')[0]
        dirs[top] = dirs.get(top, 0) + 1

    return {
        "status": "OK",
        "output_dir": str(output),
        "total_files": len(file_list),
        "top_level": dirs,
        "has_manifest": "AndroidManifest.xml" in file_list,
        "has_dex": any(f.endswith('.dex') for f in file_list),
        "has_libs": any(f.startswith('lib/') for f in file_list),
        "has_assets": any(f.startswith('assets/') for f in file_list),
    }


def apk_detect_packer(unpacked_dir: str) -> dict:
    """Detect APK packer by checking for known .so files in lib/ AND assets/ directories.

    Some packers (e.g. 360加固) place their .so files in assets/ rather than lib/
    to evade detection. This function scans both locations.
    Also checks classes.dex for shell class strings (StubApp, DtcLoader).
    """
    # Collect .so files from both lib/ and assets/
    so_files = []
    for search_dir_name in ["lib", "assets"]:
        search_dir = Path(unpacked_dir) / search_dir_name
        if search_dir.exists():
            for root, dirs, files in os.walk(search_dir):
                for f in files:
                    if f.endswith('.so'):
                        so_files.append(f)

    evidence = []
    packer = "none"
    extra_flags = []
    scan_sources = []

    # Check in order of specificity (strongest/most specific first)
    if any('libjiagu' in f for f in so_files):
        packer = "360加固"
        evidence = [f for f in so_files if 'libjiagu' in f]
        scan_sources.append("so_files")
    elif any('libnesec' in f for f in so_files):
        packer = "网易易盾"
        evidence = [f for f in so_files if 'libnesec' in f]
        scan_sources.append("so_files")
    elif any('libshella' in f for f in so_files):
        packer = "Tencent Legu"
        evidence = [f for f in so_files if 'libshella' in f or 'libtup' in f]
        scan_sources.append("so_files")
    elif any('libDexHelper' in f for f in so_files):
        packer = "梆梆加固"
        evidence = [f for f in so_files if 'libDexHelper' in f]
        scan_sources.append("so_files")
    elif any('libexec' in f for f in so_files):
        packer = "爱加密"
        evidence = [f for f in so_files if 'libexec' in f]
        scan_sources.append("so_files")
    elif any('libijmdata' in f for f in so_files):
        packer = "爱加密(legacy)"
        evidence = [f for f in so_files if 'libijmdata' in f]
        scan_sources.append("so_files")

    # Deep check: search classes.dex for packer shell class strings
    # (catches packers that hide .so in assets/ with no identifiable filename)
    if packer == "none":
        dex_path = Path(unpacked_dir) / "classes.dex"
        if dex_path.exists():
            try:
                # Read as binary, search for ASCII/UTF-8 strings
                content = dex_path.read_bytes()
                shell_markers = {
                    "libjiagu": "360加固",
                    "StubApp": "360加固",
                    "DtcLoader": "360加固",
                    "libshella": "Tencent Legu",
                    "libDexHelper": "梆梆加固",
                    "libnesec": "网易易盾",
                }
                for marker, name in shell_markers.items():
                    if marker.encode('utf-8') in content or marker.encode('ascii') in content:
                        packer = name
                        evidence.append(f"classes.dex contains '{marker}'")
                        scan_sources.append("classes.dex_strings")
                        break
            except Exception:
                pass  # Binary read failed — skip deep check

    # Check for emulator detector (separate from packer — can coexist)
    emu_detect = [f for f in so_files if 'libemulatordetector' in f]
    if emu_detect:
        extra_flags.append("emulator_detection")

    result = {
        "packer": packer,
        "evidence": evidence,
        "confidence": 90 if evidence else 50,
        "total_so_files": len(so_files),
        "scan_sources": scan_sources if scan_sources else ["lib", "assets"],
    }
    if extra_flags:
        result["flags"] = extra_flags

    return result


def apk_decompile(apk_path: str, output_dir: str, threads: int = 4) -> dict:
    """Decompile APK to Java source using jadx."""
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)

    try:
        result = subprocess.run(
            ["jadx", "-d", str(output), "-j", str(threads), apk_path],
            capture_output=True, text=True, timeout=300
        )
        java_files = list(output.rglob("*.java"))
        return {
            "status": "OK",
            "output_dir": str(output),
            "java_files": len(java_files),
            "stderr": result.stderr[:500] if result.stderr else ""
        }
    except subprocess.TimeoutExpired:
        return {"status": "TIMEOUT", "output_dir": str(output), "java_files": 0}
    except FileNotFoundError:
        return {"status": "ERROR", "error": "jadx not installed. Download from https://github.com/skylot/jadx/releases"}


def apk_extract_manifest(unpacked_dir: str, apk_path: str | None = None) -> dict:
    """Parse AndroidManifest.xml (binary XML) using aapt, androguard, or XML fallback.

    Args:
        unpacked_dir: Path to the unpacked APK directory (must contain AndroidManifest.xml).
        apk_path: Optional path to the original APK file. Required for aapt. If omitted,
                  searches parent directories for .apk files.
    """
    manifest_path = Path(unpacked_dir) / "AndroidManifest.xml"
    if not manifest_path.exists():
        return {"status": "ERROR", "error": "AndroidManifest.xml not found in unpacked_dir"}

    # Resolve apk_path: use provided, or search parent dirs for .apk files
    if not apk_path:
        search_dir = Path(unpacked_dir).resolve()
        for _ in range(4):  # Search up to 4 parent levels
            candidates = list(search_dir.glob("*.apk"))
            if candidates:
                apk_path = str(candidates[0])
                break
            search_dir = search_dir.parent
        if not apk_path:
            # Last resort: check cwd and /tmp
            for base in [os.getcwd(), "/tmp"]:
                try:
                    for f in Path(base).glob("*.apk"):
                        apk_path = str(f)
                        break
                except Exception:
                    pass
                if apk_path:
                    break

    # Method 1: aapt dump badging (needs the ORIGINAL .apk, not unpacked dir)
    if apk_path and Path(apk_path).exists():
        try:
            result = subprocess.run(
                ["aapt", "dump", "badging", apk_path],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode == 0:
                return _parse_aapt_output(result.stdout, unpacked_dir)
        except (FileNotFoundError, Exception):
            pass  # Fall through to next method

    # Method 2: androguard (pure Python, no native dependency)
    if apk_path and Path(apk_path).exists():
        try:
            from androguard.core.bytecodes.apk import APK
            a = APK(apk_path)
            info = {
                "status": "OK",
                "method": "androguard",
                "package": a.get_package(),
                "versionName": a.get_androidversion_name() or "unknown",
                "versionCode": str(a.get_androidversion_code()) if a.get_androidversion_code() else "0",
                "permissions": a.get_permissions() or [],
                "network_pinning": _check_pinning_file(unpacked_dir),
            }
            return info
        except ImportError:
            pass  # androguard not installed
        except Exception:
            pass  # Try next method

    # Method 3: Plain XML parse (last resort — only works if manifest is not binary AXML)
    try:
        tree = ElementTree.parse(manifest_path)
        root_elem = tree.getroot()
        ns = '{http://schemas.android.com/apk/res/android}'
        package = root_elem.attrib.get('package', 'unknown')
        version_name = root_elem.attrib.get(f'{ns}versionName', 'unknown')
        version_code = root_elem.attrib.get(f'{ns}versionCode', '0')

        permissions = []
        for elem in root_elem.iter():
            if elem.tag == 'uses-permission':
                perm = elem.attrib.get(f'{ns}name', '')
                if perm:
                    permissions.append(perm)

        return {
            "status": "OK",
            "method": "xml_parse",
            "package": package,
            "versionName": version_name,
            "versionCode": version_code,
            "permissions": permissions,
            "network_pinning": _check_pinning_file(unpacked_dir),
        }
    except Exception:
        pass

    # All methods failed
    return {
        "status": "ERROR",
        "error": "Cannot parse AndroidManifest.xml. All methods failed.",
        "fix_instructions": {
            "option_a": "Install aapt: download Android SDK Build-Tools from "
                        "https://developer.android.com/studio/releases/build-tools",
            "option_b": "Install androguard: pip install androguard",
            "option_c": "Pass apk_path=<original.apk> so aapt can read the APK file",
            "option_d": "Decode with apktool: apktool d <apk> -o <dir> (produces readable XML)",
        },
        "attempted_methods": ["aapt", "androguard", "xml_parse"],
        "note": "aapt requires the ORIGINAL .apk file (not the unpacked directory).\n"
                "Pass apk_path='/path/to/app.apk' or place the .apk near the unpacked dir.",
    }


def _parse_aapt_output(stdout: str, unpacked_dir: str) -> dict:
    """Parse aapt dump badging output into structured manifest info."""
    info = {"status": "OK", "method": "aapt"}
    for line in stdout.split('\n'):
        if line.startswith('package:'):
            for part in line.split():
                if '=' in part:
                    k, v = part.split('=', 1)
                    info[k.strip()] = v.strip("'")
        elif line.startswith('uses-permission:'):
            perm = line.split("'")[1] if "'" in line else line.split(':')[1].strip()
            info.setdefault('permissions', []).append(perm)
    info['network_pinning'] = _check_pinning_file(unpacked_dir)
    return info


def _check_pinning_file(unpacked_dir: str) -> bool:
    """Check if network_security_config.xml contains certificate pinning."""
    network_config = Path(unpacked_dir) / "res" / "xml" / "network_security_config.xml"
    if network_config.exists():
        try:
            content = network_config.read_text(errors='ignore')
            return '<pin' in content or 'pin-set' in content
        except Exception:
            pass
    return False


def apk_string_search(unpacked_dir: str, patterns: list[str] | list | None = None) -> dict:
    """Search all files in unpacked APK for URL/domain/key patterns.

    Args:
        unpacked_dir: Path to the unpacked APK directory.
        patterns: Can be:
            - None: uses built-in defaults (URLs, keys, IPs)
            - list[str]: each string is a regex; results go under "custom" category
            - list of (str, str) tuples: (regex, category_name) pairs
    """
    if patterns is None:
        patterns = [
            (r'https?://[a-zA-Z0-9][-a-zA-Z0-9]*(?:\.[a-zA-Z0-9][-a-zA-Z0-9]*)+(?::\d+)?(?:/[\w\-./?%&=]*)?', 'domains'),
            (r'[A-Za-z0-9+/=]{32,}', 'keys'),
            (r'\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b', 'ips'),
        ]

    results = {}
    search_dir = Path(unpacked_dir)

    text_extensions = {'.xml', '.json', '.txt', '.js', '.html', '.htm', '.css', '.properties',
                       '.smali', '.java', '.kt', '.gradle', '.yml', '.yaml', '.md'}
    skip_dirs = {'lib', 'META-INF'}

    for file_path in search_dir.rglob('*'):
        if file_path.is_dir():
            continue
        if any(skip in str(file_path) for skip in skip_dirs):
            continue

        suffix = file_path.suffix.lower()
        if suffix not in text_extensions and file_path.stat().st_size > 1024 * 1024:
            continue

        try:
            content = file_path.read_text(errors='ignore')
        except Exception:
            continue

        for pattern_entry in patterns:
            # Handle both list[str] and list[tuple] formats
            if isinstance(pattern_entry, str):
                pattern, key = pattern_entry, "custom"
            else:
                pattern, key = pattern_entry

            if key not in results:
                results[key] = []

            for m in re.finditer(pattern, content):
                val = m.group(0)
                if val not in results[key]:
                    results[key].append(val)

    # Apply per-category limits
    limits = {"domains": 50, "keys": 100, "ips": 20}
    for key in results:
        limit = limits.get(key, 200)
        results[key] = results[key][:limit]

    return {"status": "OK", **results}
