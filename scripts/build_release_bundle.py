"""
scripts/build_release_bundle.py - Standalone Windows 11 Installer & Clean Bundle Packager
Builds:
1. VoiceAuth-Setup.exe: Single-file Windows 11 setup executable with embedded runtime payload.
2. VoiceAuth-Win11-Setup.zip: Clean archive containing ONLY the single installer and README.md.
3. SHA256SUMS.txt: Verification checksums for generated artifacts.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile
from typing import List, Tuple

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

RUNTIME_ROOT_FILES = [
    "VERSION",
    "download_models.py",
    "verify_voice.py",
    "install_win11.bat",
    "install_service.bat",
    "register_provider.bat",
]

RUNTIME_DIRS = [
    "core_engine",
    "enrollment_app",
    "scripts",
    "service",
    "credential_provider",
]

RUNTIME_EXTENSIONS = {
    ".py",
    ".txt",
    ".bat",
    ".reg",
    ".ico",
    ".dll",
    ".exe",
}

EXCLUDED_FILENAMES = {
    "user_voiceprint.dat",
    "vault.dat",
    "mic_config.json",
    "python_path.txt",
    "auth_debug.log",
    "test_user_voiceprint.dat",
    "test_temp_roundtrip.wav",
    "post_next_issues.py",
    "sprint_schedule.json",
    "serve_portal.py",
    "build.bat",
    "nul",
    "con",
    "prn",
    "aux",
}

EXCLUDED_DIRS = {"__pycache__", "voiceprints", "vault"}

EXCLUDED_PREFIXES = ("test_", "verify_", "benchmark_")

CUSTOMER_README = """# VoiceAuth for Windows 11

Offline voice authentication and Windows 11 lock screen sign-in.

## Quick Install
1. Double-click **VoiceAuth-Setup.exe** (approve the Windows Administrator prompt).
2. If Windows Defender SmartScreen displays *Windows protected your PC* on an unsigned open-source build, verify the SHA-256 hash against **SHA256SUMS.txt**, then choose **More info -> Run anyway**.
3. Wait for setup to install VoiceAuth and open the desktop app automatically.
4. Inside **Enroll Voice**, pick your microphone, click **Test Mic (2s)**, record 5-6 variations of your passphrase, and save.
5. Open **One-Click Setup** and **Password Vault** inside the app, then press **Win + L** to unlock Windows with your voice.
"""


def compute_sha256(file_path: str) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def should_include_runtime(rel_path: str, filename: str) -> bool:
    """Strictly filter out developer markdown docs, tests, C++/C# sources, and secrets."""
    norm = rel_path.replace("\\", "/")
    parts = [p.lower() for p in norm.split("/") if p]
    if any(part in EXCLUDED_DIRS or part.startswith(".") for part in parts[:-1]):
        return False
    lower = filename.lower()
    if lower == ".env" or lower.startswith(".env."):
        return False
    if lower in EXCLUDED_FILENAMES:
        return False
    if lower.startswith(EXCLUDED_PREFIXES) and lower.endswith((".py", ".exe")):
        return False
    _, ext = os.path.splitext(lower)
    return ext in RUNTIME_EXTENSIONS


def collect_runtime_files(base_dir: str = BASE_DIR) -> List[Tuple[str, str]]:
    """Collect minimal runtime-only files (zero extra .md files, zero test_*.py files)."""
    collected: List[Tuple[str, str]] = []
    for fname in RUNTIME_ROOT_FILES:
        full = os.path.join(base_dir, fname)
        if os.path.isfile(full):
            collected.append((full, fname))

    for folder in RUNTIME_DIRS:
        folder_path = os.path.join(base_dir, folder)
        if not os.path.isdir(folder_path):
            continue
        for root, dirs, files in os.walk(folder_path):
            dirs[:] = sorted(
                d for d in dirs if d.lower() not in EXCLUDED_DIRS and not d.startswith(".")
            )
            for file in sorted(files):
                full = os.path.join(root, file)
                if not os.path.isfile(full):
                    continue
                rel = os.path.relpath(full, base_dir)
                if should_include_runtime(rel, file):
                    collected.append((full, rel))
    return collected


def build_runtime_payload(payload_zip_path: str, base_dir: str = BASE_DIR) -> int:
    """Write minimal runtime payload ZIP used by VoiceAuth-Setup.exe."""
    import datetime
    import json

    collected = collect_runtime_files(base_dir=base_dir)
    os.makedirs(os.path.dirname(os.path.abspath(payload_zip_path)), exist_ok=True)
    with zipfile.ZipFile(payload_zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        gitkeep = os.path.join(base_dir, "models", ".gitkeep")
        if os.path.isfile(gitkeep):
            zf.write(gitkeep, "models/.gitkeep")
        version_file = os.path.join(base_dir, "VERSION")
        ver = "3.0.0"
        if os.path.isfile(version_file):
            with open(version_file, "r", encoding="utf-8") as vf:
                ver = vf.read().strip().lstrip("vV") or ver
        meta_json = json.dumps(
            {
                "version": ver,
                "built_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
            indent=2,
        )
        zf.writestr("build_meta.json", meta_json)
        try:
            from scripts.build_desktop_exe import generate_fluent_ico
            ico_tmp = os.path.join(os.path.dirname(os.path.abspath(payload_zip_path)), "voiceauth.ico")
            generate_fluent_ico(ico_tmp)
            if os.path.isfile(ico_tmp):
                zf.write(ico_tmp, "voiceauth.ico")
        except Exception:
            pass
        for full_path, rel_path in collected:
            zf.write(full_path, rel_path.replace("\\", "/"))
    return len(collected)


SETUP_MANIFEST_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<assembly xmlns="urn:schemas-microsoft-com:asm.v1" manifestVersion="1.0">
  <assemblyIdentity version="{version}.0" processorArchitecture="amd64" name="VoiceAuth.Setup" type="win32"/>
  <description>VoiceAuth for Windows 11 Installer</description>
  <trustInfo xmlns="urn:schemas-microsoft-com:asm.v3">
    <security>
      <requestedPrivileges>
        <requestedExecutionLevel level="asInvoker" uiAccess="false"/>
      </requestedPrivileges>
    </security>
  </trustInfo>
  <compatibility xmlns="urn:schemas-microsoft-com:compatibility.v1">
    <application>
      <supportedOS Id="{{8e0f7a12-bfb3-4fe8-b9a5-48fd50a15a9a}}"/>
    </application>
  </compatibility>
</assembly>
"""


def find_signtool() -> str | None:
    """Locate Windows SDK signtool.exe when Authenticode signing is configured."""
    on_path = shutil.which("signtool.exe")
    if on_path:
        return on_path
    kits_root = r"C:\Program Files (x86)\Windows Kits\10\bin"
    if os.path.isdir(kits_root):
        for root, _, files in os.walk(kits_root):
            if "signtool.exe" in files and root.lower().endswith("\\x64"):
                return os.path.join(root, "signtool.exe")
    return None


def sign_authenticode(file_path: str) -> bool:
    """Sign a PE binary with a real CA PFX when CODESIGN_PFX_PATH is provided."""
    pfx_path = os.environ.get("CODESIGN_PFX_PATH") or os.environ.get("VOICEAUTH_PFX_PATH")
    pfx_pass = os.environ.get("CODESIGN_PFX_PASSWORD") or os.environ.get("VOICEAUTH_PFX_PASSWORD") or ""
    if not pfx_path or not os.path.isfile(pfx_path) or not os.path.isfile(file_path):
        return False
    signtool = find_signtool()
    if not signtool:
        return False
    cmd = [
        signtool,
        "sign",
        "/fd",
        "SHA256",
        "/tr",
        "http://timestamp.digicert.com",
        "/td",
        "SHA256",
        "/f",
        pfx_path,
    ]
    if pfx_pass:
        cmd.extend(["/p", pfx_pass])
    cmd.append(file_path)
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0


def build_setup_exe(output_dir: str, base_dir: str = BASE_DIR) -> str | None:
    """Compile standalone VoiceAuth-Setup.exe with embedded minimal runtime payload on Windows."""
    csc = r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
    setup_cs = os.path.join(base_dir, "installer", "VoiceAuthSetup.cs")
    if os.name != "nt" or not os.path.isfile(csc) or not os.path.isfile(setup_cs):
        return None

    os.makedirs(output_dir, exist_ok=True)
    out_exe = os.path.join(output_dir, "VoiceAuth-Setup.exe")
    version_file = os.path.join(base_dir, "VERSION")
    ver = "3.0.0"
    if os.path.isfile(version_file):
        with open(version_file, "r", encoding="utf-8") as vf:
            ver = vf.read().strip().lstrip("vV") or ver

    with tempfile.TemporaryDirectory() as work:
        payload_zip = os.path.join(work, "payload.zip")
        build_runtime_payload(payload_zip, base_dir=base_dir)
        ico_file = os.path.join(work, "voiceauth.ico")
        manifest_file = os.path.join(work, "setup.manifest")
        with open(manifest_file, "w", encoding="utf-8") as mf:
            mf.write(SETUP_MANIFEST_XML.format(version=ver))

        cmd = [
            csc,
            "/nologo",
            "/optimize+",
            "/target:winexe",
            f"/out:{out_exe}",
            f"/win32manifest:{manifest_file}",
            "/r:System.dll",
            "/r:System.Drawing.dll",
            "/r:System.Windows.Forms.dll",
            "/r:System.IO.Compression.dll",
            "/r:System.IO.Compression.FileSystem.dll",
            f"/resource:{payload_zip},payload.zip",
        ]
        if os.path.isfile(ico_file):
            cmd.append(f"/win32icon:{ico_file}")
        cmd.append(setup_cs)

        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0 or not os.path.isfile(out_exe):
            raise RuntimeError(f"Failed compiling VoiceAuth-Setup.exe:\n{res.stdout}\n{res.stderr}")
        sign_authenticode(out_exe)
    return out_exe


def build_bundle(output_dir: str, require_binaries: bool = False) -> str:
    os.makedirs(output_dir, exist_ok=True)
    zip_path = os.path.join(output_dir, "VoiceAuth-Win11-Setup.zip")
    sums_path = os.path.join(output_dir, "SHA256SUMS.txt")

    required_bins = [
        os.path.join(BASE_DIR, "credential_provider", "VoiceCredentialProvider.dll"),
        os.path.join(BASE_DIR, "service", "VoiceAuthService.exe"),
    ]
    missing_bins = [b for b in required_bins if not os.path.exists(b)]
    if missing_bins and require_binaries:
        raise FileNotFoundError(f"Required compiled binaries missing: {missing_bins}")

    setup_exe = build_setup_exe(output_dir, base_dir=BASE_DIR)

    with tempfile.TemporaryDirectory() as tmp:
        customer_readme = os.path.join(tmp, "README.md")
        with open(customer_readme, "w", encoding="utf-8") as rf:
            rf.write(CUSTOMER_README)

        manifest_lines: List[str] = []
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            if setup_exe and os.path.isfile(setup_exe):
                zf.write(setup_exe, "VoiceAuthentication/VoiceAuth-Setup.exe")
                zf.write(customer_readme, "VoiceAuthentication/README.md")
                manifest_lines.append(f"{compute_sha256(setup_exe)}  VoiceAuth-Setup.exe")
            else:
                # Non-Windows CI fallback keeps root strictly minimal (install_win11.bat + README.md + runtime/)
                install_bat = os.path.join(BASE_DIR, "install_win11.bat")
                if os.path.isfile(install_bat):
                    zf.write(install_bat, "VoiceAuthentication/install_win11.bat")
                zf.write(customer_readme, "VoiceAuthentication/README.md")
                for full_path, rel_path in collect_runtime_files(BASE_DIR):
                    arcname = os.path.join("VoiceAuthentication", "runtime", rel_path).replace("\\", "/")
                    zf.write(full_path, arcname)

    zip_sha = compute_sha256(zip_path)
    with open(sums_path, "w", encoding="utf-8") as sf:
        if setup_exe and os.path.isfile(setup_exe):
            sf.write(f"{compute_sha256(setup_exe)}  VoiceAuth-Setup.exe\n")
        sf.write(f"{zip_sha}  VoiceAuth-Win11-Setup.zip\n")

    size_mb = os.path.getsize(zip_path) / (1024.0 * 1024.0)
    print(f"[SUCCESS] Packaged clean installer -> {zip_path} ({size_mb:.2f} MB)")
    print(f"[SUCCESS] SHA256 (VoiceAuth-Win11-Setup.zip): {zip_sha}")
    print(f"[SUCCESS] Checksum manifest -> {sums_path}")
    return zip_path


def build_installer_command(
    base_dir: str = BASE_DIR,
    output_dir: str = None,
    iscc_path: str = "ISCC.exe",
) -> list:
    """Return Inno Setup command to compile installer/VoiceAuth.iss into VoiceAuth-Setup.exe."""
    out = output_dir or os.path.join(base_dir, "dist")
    iss_path = os.path.join(base_dir, "installer", "VoiceAuth.iss")
    if not os.path.isfile(iss_path):
        raise FileNotFoundError(f"Installer script missing at {iss_path}")
    return [iscc_path, f"/O{out}", iss_path]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Build standalone VoiceAuth-Setup.exe, clean ZIP, and SHA256SUMS.")
    parser.add_argument("--out", default=os.path.join(BASE_DIR, "dist"), help="Output directory")
    parser.add_argument("--require-binaries", action="store_true", help="Fail if DLL/EXE binaries are missing")
    args = parser.parse_args()

    build_bundle(args.out, require_binaries=args.require_binaries)
