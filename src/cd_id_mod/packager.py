"""Deterministic release packager for NexusMods and GitHub Releases."""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cd_id_mod.codec import parse_paloc_container

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
FORBIDDEN_SUFFIXES = frozenset({".dll", ".asi", ".exe", ".so", ".dylib", ".bat", ".ps1", ".sh"})
HOMEPAGE_URL = "https://github.com/aldiz1711/crimson-desert-id-mod"
CDUMM_NEXUS_URL = "https://www.nexusmods.com/crimsondesert/mods/207"
DEFAULT_AUTHOR = "Zidane Adhitya (imagination1711)"

LayoutKind = Literal["cdumm_vfs", "manual_runtime"]


@dataclass(frozen=True)
class PackageSpec:
    variant: str
    archive_name: str
    display_name: str
    description: str
    stage_dir: Path
    layout: LayoutKind


@dataclass(frozen=True)
class PackagedArchive:
    variant: str
    zip_path: Path
    size_bytes: int
    sha256: str
    table_count: int
    entry_count: int


@dataclass(frozen=True)
class ReleasePackageResult:
    version: str
    game_build: str
    steam_build_id: str
    out_dir: Path
    archives: list[PackagedArchive]
    checksums_path: Path


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_atomic(dst: Path, data: bytes) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    with open(tmp, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, dst)


def _load_verified_stage(stage_dir: Path) -> tuple[bytes, list[tuple[str, bytes]]]:
    manifest_path = stage_dir / "manifest.tsv"
    files_dir = stage_dir / "files"
    if not manifest_path.is_file() or not files_dir.is_dir():
        raise ValueError(f"Incomplete staged bundle at {stage_dir}")
    if manifest_path.is_symlink() or files_dir.is_symlink():
        raise ValueError(f"Refusing symlink in staged bundle at {stage_dir}")

    manifest_bytes = manifest_path.read_bytes()
    lines = [ln for ln in manifest_bytes.decode("utf-8").splitlines() if ln.strip()]
    if len(lines) < 2 or not lines[0].startswith("cdumm-runtime-manifest\t"):
        raise ValueError(f"Invalid manifest header in {manifest_path}")

    files_root = files_dir.resolve()
    tables: list[tuple[str, bytes]] = []
    for line in lines[1:]:
        parts = line.split("\t")
        if len(parts) != 4:
            raise ValueError(f"Malformed manifest entry: {line}")
        game_path, rel_path, size_str, expected_sha = parts
        norm = game_path.replace("\\", "/").lstrip("/").lower()
        if rel_path != norm:
            raise ValueError(f"Manifest path mismatch: {game_path} != {rel_path}")
        if not norm.startswith("gamedata/stringtable/") or not norm.endswith(".paloc"):
            raise ValueError(f"Unexpected staged entry path: {game_path}")
        if any(seg in ("", ".", "..") for seg in norm.split("/")):
            raise ValueError(f"Unsafe path segment in {game_path}")

        src = files_dir / norm
        if src.is_symlink() or not src.is_file():
            raise ValueError(f"Missing staged table file: {src}")
        if not src.resolve().is_relative_to(files_root):
            raise ValueError(f"Staged file escapes root: {src}")

        body = src.read_bytes()
        if len(body) != int(size_str):
            raise ValueError(f"Size mismatch for {norm}: expected {size_str}, got {len(body)}")
        actual_sha = _sha256_bytes(body)
        if actual_sha != expected_sha:
            raise ValueError(f"SHA-256 mismatch for {norm}: expected {expected_sha}, got {actual_sha}")

        parse_paloc_container(body)
        tables.append((norm, body))

    return manifest_bytes, sorted(tables, key=lambda item: item[0])


def _render_readme_txt(
    spec: PackageSpec,
    *,
    version: str,
    game_build: str,
    steam_build_id: str,
    table_count: int,
) -> bytes:
    if spec.layout == "cdumm_vfs":
        install_id = (
            "1. Pasang CDUMM (Crimson Desert Ultimate Mods Manager):\n"
            f"   {CDUMM_NEXUS_URL}\n"
            "2. Di CDUMM, buka Settings > Game lalu aktifkan 'Runtime plugin' (wajib untuk versi game 2.07.03).\n"
            "3. Tarik dan lepas file ZIP ini langsung ke jendela CDUMM (atau gunakan Mod Manager Download), lalu klik Apply.\n"
            "4. Khusus Linux / Steam Deck (Proton), tambahkan opsi peluncuran Steam:\n"
            '   WINEDLLOVERRIDES="winmm=n,b" %command%\n'
            "5. Jalankan game. Untuk mencopot tanpa menyentuh file bawaan, nonaktifkan mod di CDUMM lalu klik Apply."
        )
        install_en = (
            "1. Install CDUMM (Crimson Desert Ultimate Mods Manager):\n"
            f"   {CDUMM_NEXUS_URL}\n"
            "2. In CDUMM, open Settings > Game and enable 'Runtime plugin' (required for game version 2.07.03).\n"
            "3. Drag and drop this ZIP into CDUMM (or use Mod Manager Download), then click Apply.\n"
            "4. On Linux / Steam Deck (Proton), add the Steam Launch Option:\n"
            '   WINEDLLOVERRIDES="winmm=n,b" %command%\n'
            "5. Launch the game. To uninstall cleanly, disable the mod in CDUMM and click Apply."
        )
    else:
        install_id = (
            "Paket ini berisi folder bin64/cdumm/files/ dan bin64/cdumm/manifest.tsv tanpa biner .dll/.asi.\n"
            f"1. Pastikan CdummRuntime.asi dan winmm.dll dari CDUMM ({CDUMM_NEXUS_URL}) sudah ada di folder bin64/ game.\n"
            "2. Ekstrak folder bin64/ dari ZIP ini ke folder instalasi Crimson Desert.\n"
            "3. Khusus Linux / Steam Deck (Proton), tambahkan opsi peluncuran Steam:\n"
            '   WINEDLLOVERRIDES="winmm=n,b" %command%\n'
            "4. Jalankan game dan periksa bin64/cdumm/runtime.log.\n"
            "5. Untuk mencopot bersih, hapus bin64/cdumm/manifest.tsv dan folder bin64/cdumm/files/."
        )
        install_en = (
            "This bundle contains bin64/cdumm/files/ and bin64/cdumm/manifest.tsv with no third-party .dll/.asi binaries.\n"
            f"1. Ensure CdummRuntime.asi and winmm.dll from CDUMM ({CDUMM_NEXUS_URL}) are present in the game's bin64/ folder.\n"
            "2. Extract bin64/ from this ZIP into your Crimson Desert installation directory.\n"
            "3. On Linux / Steam Deck (Proton), add the Steam Launch Option:\n"
            '   WINEDLLOVERRIDES="winmm=n,b" %command%\n'
            "4. Launch the game and check bin64/cdumm/runtime.log.\n"
            "5. To uninstall cleanly, delete bin64/cdumm/manifest.tsv and bin64/cdumm/files/."
        )

    text = (
        f"{spec.display_name} v{version}\n"
        f"Target game version: {game_build} (Steam build {steam_build_id})\n"
        f"String tables included: {table_count} of 45 (UI, item names, and skill names stay English)\n"
        f"Source repository (MIT): {HOMEPAGE_URL}\n"
        "\n"
        "=== INSTALASI (BAHASA INDONESIA) ===\n"
        f"{install_id}\n"
        "\n"
        "=== INSTALLATION (ENGLISH) ===\n"
        f"{install_en}\n"
    )
    return text.encode("utf-8")


def _write_deterministic_zip(zip_path: Path, entries: dict[str, bytes]) -> tuple[int, str]:
    for name in entries:
        lower = name.lower()
        if any(lower.endswith(sfx) for sfx in FORBIDDEN_SUFFIXES):
            raise ValueError(f"Refusing to pack executable or binary loader file: {name}")

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = zip_path.with_name(zip_path.name + ".tmp")
    with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for arcname in sorted(entries):
            info = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, entries[arcname])

    data = tmp_path.read_bytes()
    os.replace(tmp_path, zip_path)
    return len(data), _sha256_bytes(data)


def build_single_package(
    spec: PackageSpec,
    *,
    version: str,
    game_build: str,
    steam_build_id: str,
    license_path: Path,
    out_dir: Path,
) -> PackagedArchive:
    if not license_path.is_file():
        raise ValueError(f"Missing license file: {license_path}")

    manifest_bytes, tables = _load_verified_stage(spec.stage_dir)
    entries: dict[str, bytes] = {}
    checksum_lines: list[str] = []

    if spec.layout == "cdumm_vfs":
        for norm, body in tables:
            entries[norm] = body
            checksum_lines.append(f"{_sha256_bytes(body)}  {norm}")

        modinfo = {
            "name": spec.display_name,
            "version": version,
            "author": DEFAULT_AUTHOR,
            "description": spec.description,
            "game_version": game_build,
            "steam_build_id": steam_build_id,
            "variant": spec.variant,
            "license": "MIT",
            "homepage": HOMEPAGE_URL,
            "tables": [Path(norm).name for norm, _ in tables],
        }
        entries["modinfo.json"] = (json.dumps(modinfo, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    else:
        for norm, body in tables:
            dst = f"bin64/cdumm/files/{norm}"
            entries[dst] = body
            checksum_lines.append(f"{_sha256_bytes(body)}  {dst}")
        entries["bin64/cdumm/manifest.tsv"] = manifest_bytes
        checksum_lines.append(f"{_sha256_bytes(manifest_bytes)}  bin64/cdumm/manifest.tsv")

    entries["README.txt"] = _render_readme_txt(
        spec,
        version=version,
        game_build=game_build,
        steam_build_id=steam_build_id,
        table_count=len(tables),
    )
    entries["LICENSE"] = license_path.read_bytes()

    report_path = spec.stage_dir / "BUILD-REPORT.md"
    if report_path.is_file():
        entries["BUILD-REPORT.md"] = report_path.read_bytes()

    entries["CHECKSUMS-SHA256.txt"] = ("\n".join(checksum_lines) + "\n").encode("utf-8")

    zip_path = out_dir / spec.archive_name
    size_bytes, sha = _write_deterministic_zip(zip_path, entries)
    return PackagedArchive(
        variant=spec.variant,
        zip_path=zip_path,
        size_bytes=size_bytes,
        sha256=sha,
        table_count=len(tables),
        entry_count=len(entries),
    )


def build_release_packages(
    *,
    version: str,
    full_stage_dir: Path,
    tier1_stage_dir: Path | None,
    out_dir: Path,
    license_path: Path,
    game_build: str = "2.07.03",
    steam_build_id: str = "27471360",
) -> ReleasePackageResult:
    specs: list[PackageSpec] = [
        PackageSpec(
            variant="full-story-hints",
            archive_name=f"CrimsonDesert-BahasaIndonesia-StoryAndHints-v{version}-build{steam_build_id}.zip",
            display_name="Crimson Desert - Bahasa Indonesia (Story, Hints & Codex)",
            description=(
                "Bahasa Indonesia localization for 16 story, dialogue, tutorial hint, quest, "
                "and Pywel codex tables while keeping UI menus, item names, and skill names in English."
            ),
            stage_dir=full_stage_dir,
            layout="cdumm_vfs",
        ),
        PackageSpec(
            variant="manual-runtime",
            archive_name=f"CrimsonDesert-BahasaIndonesia-ManualRuntime-v{version}-build{steam_build_id}.zip",
            display_name="Crimson Desert - Bahasa Indonesia (Manual Runtime Bundle)",
            description=(
                "Manual bin64/cdumm/ files and manifest.tsv bundle for players running CdummRuntime.asi "
                "without the CDUMM GUI. Contains no third-party DLL or ASI binaries."
            ),
            stage_dir=full_stage_dir,
            layout="manual_runtime",
        ),
    ]
    if tier1_stage_dir is not None:
        specs.insert(
            1,
            PackageSpec(
                variant="story-only",
                archive_name=f"CrimsonDesert-BahasaIndonesia-StoryOnly-v{version}-build{steam_build_id}.zip",
                display_name="Crimson Desert - Bahasa Indonesia (Story Only Lite)",
                description=(
                    "Lightweight Bahasa Indonesia localization for the 5 core story and dialogue tables "
                    "only. Tutorials, hints, codex, UI, items, and skills stay English."
                ),
                stage_dir=tier1_stage_dir,
                layout="cdumm_vfs",
            ),
        )

    out_dir.mkdir(parents=True, exist_ok=True)
    archives: list[PackagedArchive] = []
    checksum_lines: list[str] = []
    for spec in specs:
        built = build_single_package(
            spec,
            version=version,
            game_build=game_build,
            steam_build_id=steam_build_id,
            license_path=license_path,
            out_dir=out_dir,
        )
        archives.append(built)
        checksum_lines.append(f"{built.sha256}  {built.zip_path.name}")

    checksums_path = out_dir / "RELEASE-CHECKSUMS-SHA256.txt"
    _write_atomic(checksums_path, ("\n".join(checksum_lines) + "\n").encode("utf-8"))

    return ReleasePackageResult(
        version=version,
        game_build=game_build,
        steam_build_id=steam_build_id,
        out_dir=out_dir,
        archives=archives,
        checksums_path=checksums_path,
    )
