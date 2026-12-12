"""Unit tests ensuring build_release_bundle.py excludes private files and directories (Issue #190)."""

from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from scripts import build_release_bundle

REPO_ROOT = Path(__file__).resolve().parent.parent

MINIMAL_ROOT_FILES = (
    "VERSION",
    "install_win11.bat",
    "download_models.py",
)

FORBIDDEN_DIR_NAMES = {"voiceprints", "vault"}
FORBIDDEN_FILE_NAMES = {"auth_debug.log", ".env"}


def _create_minimal_workspace(workspace: Path) -> None:
    """Copy minimal release files into a temporary workspace without .git or build artifacts."""
    workspace.mkdir(parents=True, exist_ok=True)
    for rel in MINIMAL_ROOT_FILES:
        src = REPO_ROOT / rel
        if src.is_file():
            shutil.copy2(src, workspace / rel)

    # Ensure at least one legitimate runtime module exists in a walked RUNTIME_DIR.
    core_dir = workspace / "core_engine"
    core_dir.mkdir(parents=True, exist_ok=True)
    (core_dir / "__init__.py").write_text("# minimal runtime package\n", encoding="utf-8")
    (core_dir / "verifier.py").write_text("def ok() -> bool:\n    return True\n", encoding="utf-8")


def _populate_private_files(workspace: Path) -> None:
    """Create dummy private files at workspace root and nested inside runtime directories."""
    private_files = [
        "voiceprints/dummy_user.npy",
        "voiceprints/nested/profile.txt",
        "vault/secret_key.bin",
        "vault/nested/credentials.txt",
        "auth_debug.log",
        ".env",
        ".env.local",
        "core_engine/voiceprints/user_embed.npy",
        "core_engine/voiceprints/leaked.py",
        "service/vault/secret.bin",
        "service/vault/leaked_keys.txt",
        "service/auth_debug.log",
        "enrollment_app/.env",
        "enrollment_app/.env.local",
        "enrollment_app/.env.txt",
    ]
    for rel in private_files:
        target = workspace / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"dummy secret content for {rel}\n", encoding="utf-8")


def _assert_no_private_members(namelist: list[str]) -> None:
    """Assert no archived path contains or starts with voiceprints/, vault/, auth_debug.log, or .env."""
    for raw_name in namelist:
        norm = raw_name.replace("\\", "/").lstrip("/")
        lower_norm = norm.lower()
        assert not lower_norm.startswith(("voiceprints/", "vault/", "auth_debug.log", ".env")), (
            f"Private path leaked at archive root: {norm}"
        )
        assert "/voiceprints/" not in lower_norm and "/vault/" not in lower_norm, (
            f"Private directory leaked in archive member: {norm}"
        )

        parts = [p for p in lower_norm.split("/") if p]
        for part in parts[:-1]:
            assert part not in FORBIDDEN_DIR_NAMES, f"Forbidden directory {part!r} in {norm}"
        if parts:
            filename = parts[-1]
            assert filename not in FORBIDDEN_FILE_NAMES, f"Forbidden file {filename!r} in {norm}"
            assert not filename.startswith(".env."), f"Forbidden env variant {filename!r} in {norm}"


def test_build_bundle_excludes_private_paths(tmp_path: Path, monkeypatch) -> None:
    workspace = tmp_path / "workspace"
    out_dir = tmp_path / "dist"
    _create_minimal_workspace(workspace)
    _populate_private_files(workspace)

    monkeypatch.setattr(build_release_bundle, "BASE_DIR", str(workspace))

    zip_path = Path(build_release_bundle.build_bundle(output_dir=str(out_dir), require_binaries=False))
    assert zip_path.is_file()
    assert zip_path.name == "VoiceAuth-Win11-Setup.zip"

    with zipfile.ZipFile(zip_path, "r") as zf:
        names = [n.replace("\\", "/") for n in zf.namelist()]

    assert "VoiceAuthentication/README.md" in names
    assert "VoiceAuthentication/install_win11.bat" in names
    assert "VoiceAuthentication/runtime/core_engine/verifier.py" in names
    _assert_no_private_members(names)


def test_build_runtime_payload_excludes_private_paths(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    payload_zip = tmp_path / "payload.zip"
    _create_minimal_workspace(workspace)
    _populate_private_files(workspace)

    count = build_release_bundle.build_runtime_payload(str(payload_zip), base_dir=str(workspace))
    assert count > 0
    assert payload_zip.is_file()

    with zipfile.ZipFile(payload_zip, "r") as zf:
        names = [n.replace("\\", "/") for n in zf.namelist()]

    assert "core_engine/verifier.py" in names
    _assert_no_private_members(names)
