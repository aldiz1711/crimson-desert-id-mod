"""Staging, installation, and rollback for CdummRuntime.asi on Crimson Desert 2.07.03."""

from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from cd_id_mod.codec import GameBuildId, read_game_build_id

MANIFEST_MAGIC = "cdumm-runtime-manifest"
MANIFEST_VERSION = 1

KNOWN_SUPPORTED_BUILDS: dict[str, GameBuildId] = {
    "2.07.03": GameBuildId(
        exe_size=326_183_832,
        pe_timestamp=0x6B23_86B5,
        size_of_image=0x13C1_F000,
        paver_hex="0200070003000100000006000000646c635f30311000000048a5b8b0",
    ),
}


@dataclass(frozen=True)
class StagedTable:
    game_path: str
    size: int
    sha256: str


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_atomic(dst: Path, data: bytes) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, dst)


def format_manifest_header(build: GameBuildId) -> str:
    return "\t".join(
        [
            MANIFEST_MAGIC,
            f"v={MANIFEST_VERSION}",
            f"exe_size={build.exe_size}",
            f"pe_timestamp=0x{build.pe_timestamp:08X}",
            f"size_of_image=0x{build.size_of_image:X}",
            f"paver={build.paver_hex}",
        ]
    )


def detect_supported_build(build: GameBuildId) -> str | None:
    for name, known in KNOWN_SUPPORTED_BUILDS.items():
        if build == known:
            return name
    return None


def _validate_rel_game_path(game_path: str) -> str:
    norm = game_path.replace("\\", "/").lstrip("/").lower()
    if not norm.startswith("gamedata/stringtable/") or not norm.endswith(".paloc"):
        raise ValueError(f"Refusing unexpected runtime target path: {game_path}")
    segs = norm.split("/")
    if any(seg in ("", ".", "..") for seg in segs):
        raise ValueError(f"Refusing unsafe path segment in runtime target: {game_path}")
    return norm


def stage_runtime_bundle(
    game_dir: Path,
    tables: dict[str, bytes],
    out_dir: Path,
) -> list[StagedTable]:
    """Write decrypted PALOC containers and manifest.tsv into an isolated staging directory."""
    if not tables:
        raise ValueError("Cannot stage empty table map")
    build = read_game_build_id(game_dir)
    if detect_supported_build(build) is None:
        raise ValueError(
            f"Unsupported Crimson Desert build: exe_size={build.exe_size} "
            f"pe_timestamp=0x{build.pe_timestamp:08X} paver={build.paver_hex}"
        )

    if out_dir.is_symlink():
        raise ValueError(f"Refusing symlink staging directory: {out_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    files_root = out_dir / "files"
    if files_root.is_symlink():
        raise ValueError(f"Refusing symlink files directory: {files_root}")
    if files_root.exists():
        shutil.rmtree(files_root)
    files_root.mkdir(parents=True, exist_ok=True)
    files_root_resolved = files_root.resolve()

    manifest_lines = [format_manifest_header(build)]
    checksum_lines: list[str] = []
    staged: list[StagedTable] = []

    for game_path in sorted(tables):
        body = tables[game_path]
        norm = _validate_rel_game_path(game_path)
        sha = _sha256_bytes(body)
        dst = files_root / norm
        if not dst.resolve().is_relative_to(files_root_resolved):
            raise ValueError(f"Target path escapes staging root: {game_path}")
        _write_atomic(dst, body)
        manifest_lines.append(f"{norm}\t{norm}\t{len(body)}\t{sha}")
        checksum_lines.append(f"{sha}  files/{norm}")
        staged.append(StagedTable(game_path=norm, size=len(body), sha256=sha))

    manifest_bytes = ("\n".join(manifest_lines) + "\n").encode("utf-8")
    _write_atomic(out_dir / "manifest.tsv", manifest_bytes)
    checksum_lines.append(f"{_sha256_bytes(manifest_bytes)}  manifest.tsv")
    _write_atomic(out_dir / "CHECKSUMS-SHA256.txt", ("\n".join(checksum_lines) + "\n").encode("utf-8"))
    return staged


def _verify_staged_manifest(game_dir: Path, stage_dir: Path) -> list[tuple[str, bytes]]:
    manifest_src = stage_dir / "manifest.tsv"
    files_src = stage_dir / "files"
    if not manifest_src.is_file() or not files_src.is_dir():
        raise ValueError(f"Incomplete staged bundle at {stage_dir}")
    if manifest_src.is_symlink() or files_src.is_symlink():
        raise ValueError(f"Refusing symlink in staged bundle: {stage_dir}")

    expected_header = format_manifest_header(read_game_build_id(game_dir))
    lines = [ln for ln in manifest_src.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if len(lines) < 2:
        raise ValueError(f"Manifest at {manifest_src} has no table entries")
    if lines[0] != expected_header:
        raise ValueError(
            f"Staged manifest build header does not match installed game.\n"
            f"  manifest: {lines[0]}\n  game:     {expected_header}"
        )

    files_root_resolved = files_src.resolve()
    verified: list[tuple[str, bytes]] = []
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) != 4:
            raise ValueError(f"Malformed manifest line: {line}")
        game_path, rel_path, size_str, expected_sha = parts
        norm = _validate_rel_game_path(game_path)
        if rel_path != norm:
            raise ValueError(f"Manifest path mismatch: {game_path} != {rel_path}")
        src_file = files_src / norm
        if src_file.is_symlink() or not src_file.is_file():
            raise ValueError(f"Missing or symlinked staged file: {src_file}")
        if not src_file.resolve().is_relative_to(files_root_resolved):
            raise ValueError(f"Staged file escapes files root: {src_file}")
        body = src_file.read_bytes()
        if len(body) != int(size_str):
            raise ValueError(f"Size mismatch for {norm}: manifest={size_str}, actual={len(body)}")
        actual_sha = _sha256_bytes(body)
        if actual_sha != expected_sha:
            raise ValueError(f"SHA-256 mismatch for {norm}: manifest={expected_sha}, actual={actual_sha}")
        verified.append((norm, body))
    return verified


def install_runtime_bundle(
    game_dir: Path,
    stage_dir: Path,
    vendor_runtime_dir: Path,
) -> dict[str, str]:
    """Install staged files and CdummRuntime.asi without touching vanilla archives."""
    bin64 = game_dir / "bin64"
    if not (bin64 / "CrimsonDesert.exe").is_file():
        raise ValueError(f"Game executable missing under {bin64}")

    verified_files = _verify_staged_manifest(game_dir, stage_dir)
    manifest_src = stage_dir / "manifest.tsv"

    winmm_src = vendor_runtime_dir / "winmm.dll"
    plugin_src = vendor_runtime_dir / "CdummRuntime.asi"
    if not winmm_src.is_file() or not plugin_src.is_file():
        raise ValueError(f"Missing winmm.dll or CdummRuntime.asi in {vendor_runtime_dir}")

    actions: dict[str, str] = {}
    for src, name in ((winmm_src, "winmm.dll"), (plugin_src, "CdummRuntime.asi")):
        dst = bin64 / name
        src_bytes = src.read_bytes()
        if dst.is_file() and _sha256_bytes(dst.read_bytes()) == _sha256_bytes(src_bytes):
            actions[name] = "unchanged"
        else:
            _write_atomic(dst, src_bytes)
            actions[name] = "installed"

    runtime_dir = bin64 / "cdumm"
    files_dst = runtime_dir / "files"
    files_dst.mkdir(parents=True, exist_ok=True)
    files_dst_resolved = files_dst.resolve()

    keep_paths: set[Path] = set()
    for norm, body in verified_files:
        dst_file = files_dst / norm
        if not dst_file.resolve().is_relative_to(files_dst_resolved):
            raise ValueError(f"Install target escapes runtime files dir: {norm}")
        _write_atomic(dst_file, body)
        keep_paths.add(dst_file.resolve())

    for old_file in list(files_dst.rglob("*")):
        if old_file.is_file() and old_file.resolve() not in keep_paths:
            old_file.unlink()

    _write_atomic(runtime_dir / "manifest.tsv", manifest_src.read_bytes())
    actions["manifest.tsv"] = f"committed ({len(keep_paths)} tables)"
    return actions


def uninstall_runtime_bundle(game_dir: Path, *, remove_loader: bool = False) -> dict[str, str]:
    """Remove manifest.tsv first so CdummRuntime.asi becomes a no-op, then clean files."""
    bin64 = game_dir / "bin64"
    runtime_dir = bin64 / "cdumm"
    actions: dict[str, str] = {}

    manifest = runtime_dir / "manifest.tsv"
    if manifest.exists():
        manifest.unlink()
        actions["manifest.tsv"] = "removed"
    else:
        actions["manifest.tsv"] = "absent"

    files_dir = runtime_dir / "files"
    if files_dir.exists():
        shutil.rmtree(files_dir)
        actions["files"] = "removed"

    if remove_loader:
        for name in ("CdummRuntime.asi", "winmm.dll"):
            p = bin64 / name
            if p.exists():
                p.unlink()
                actions[name] = "removed"

    return actions
