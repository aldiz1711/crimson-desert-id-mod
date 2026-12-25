"""Deterministic release packager for NexusMods and GitHub Releases."""

from __future__ import annotations

import hashlib
import json
import os
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from cd_id_mod.codec import parse_paloc_container
from cd_id_mod.runtime_installer import KNOWN_SUPPORTED_BUILDS, format_manifest_header

FIXED_ZIP_TIME = (2026, 1, 1, 0, 0, 0)
FORBIDDEN_SUFFIXES = frozenset({".dll", ".asi", ".exe", ".so", ".dylib", ".bat", ".cmd", ".ps1", ".sh"})
HOMEPAGE_URL = "https://github.com/aldiz1711/crimson-desert-id-mod"
CDUMM_NEXUS_URL = "https://www.nexusmods.com/crimsondesert/mods/207"
DEFAULT_AUTHOR = "Zidane Adhitya (imagination1711)"
_SAFE_TOKEN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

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


def _validate_token(label: str, value: str) -> None:
    if not _SAFE_TOKEN_RE.match(value) or ".." in value:
        raise ValueError(f"Unsafe {label}: {value!r}")


def _write_atomic(dst: Path, data: bytes) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(dst.name + ".tmp")
    try:
        with open(tmp, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, dst)
    except BaseException:
        if tmp.exists():
            tmp.unlink()
        raise


def _expected_manifest_header(game_build: str) -> str:
    known = KNOWN_SUPPORTED_BUILDS.get(game_build)
    if known is None:
        raise ValueError(f"Unknown game_build {game_build!r}; supported: {sorted(KNOWN_SUPPORTED_BUILDS)}")
    return format_manifest_header(known)


def _load_verified_stage(stage_dir: Path, *, game_build: str) -> tuple[str, bytes, list[tuple[str, bytes]]]:
    if stage_dir.is_symlink() or not stage_dir.is_dir():
        raise ValueError(f"Invalid or symlinked staged directory: {stage_dir}")

    manifest_path = stage_dir / "manifest.tsv"
    files_dir = stage_dir / "files"
    if not manifest_path.is_file() or not files_dir.is_dir():
        raise ValueError(f"Incomplete staged bundle at {stage_dir}")
    if manifest_path.is_symlink() or files_dir.is_symlink():
        raise ValueError(f"Refusing symlink in staged bundle at {stage_dir}")

    stage_root = stage_dir.resolve()
    meta_path = stage_dir / "build_meta.json"
    if meta_path.exists() or meta_path.is_symlink():
        if meta_path.is_symlink() or not meta_path.resolve().is_relative_to(stage_root):
            raise ValueError(f"Refusing symlinked build_meta.json: {meta_path}")
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        meta_build = meta.get("build_name")
        if meta_build and meta_build != game_build:
            raise ValueError(f"build_meta.json build_name {meta_build!r} != expected {game_build!r}")

    manifest_bytes = manifest_path.read_bytes()
    lines = [ln for ln in manifest_bytes.decode("utf-8").splitlines() if ln.strip()]
    expected_header = _expected_manifest_header(game_build)
    if len(lines) < 2 or lines[0] != expected_header:
        raise ValueError(
            f"Manifest header in {manifest_path} does not match game build {game_build}.\n"
            f"  got:      {lines[0] if lines else '<empty>'}\n"
            f"  expected: {expected_header}"
        )

    files_root = files_dir.resolve()
    seen: set[str] = set()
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
        if norm in seen:
            raise ValueError(f"Duplicate manifest entry: {norm}")
        seen.add(norm)

        src = files_dir / norm
        if src.is_symlink() or not src.is_file():
            raise ValueError(f"Missing or symlinked staged table file: {src}")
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

    return lines[0], manifest_bytes, sorted(tables, key=lambda item: item[0])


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
            f"2. Di CDUMM, buka Settings > Game lalu aktifkan 'Runtime plugin' (wajib untuk versi game {game_build}).\n"
            "3. Tarik dan lepas file ZIP ini langsung ke jendela CDUMM (atau gunakan Mod Manager Download), lalu klik Apply.\n"
            "4. Khusus Linux / Steam Deck (Proton), tambahkan opsi peluncuran Steam:\n"
            '   WINEDLLOVERRIDES="winmm=n,b" %command%\n'
            "5. Jalankan game. Untuk mencopot tanpa menyentuh file bawaan, nonaktifkan mod di CDUMM lalu klik Apply."
        )
        install_en = (
            "1. Install CDUMM (Crimson Desert Ultimate Mods Manager):\n"
            f"   {CDUMM_NEXUS_URL}\n"
            f"2. In CDUMM, open Settings > Game and enable 'Runtime plugin' (required for game version {game_build}).\n"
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
        f"String tables included: {table_count} (UI menus, item names, and skill names stay English)\n"
        f"Source repository (MIT): {HOMEPAGE_URL}\n"
        "\n"
        "=== INSTALASI (BAHASA INDONESIA) ===\n"
        f"{install_id}\n"
        "\n"
        "=== INSTALLATION (ENGLISH) ===\n"
        f"{install_en}\n"
    )
    return text.encode("utf-8")


def _validate_arcname(name: str) -> None:
    if not name or name.startswith("/") or "\\" in name:
        raise ValueError(f"Unsafe ZIP entry path: {name!r}")
    if any(seg in ("", ".", "..") for seg in name.split("/")):
        raise ValueError(f"Unsafe ZIP path segment: {name!r}")
    lower = name.lower()
    if any(lower.endswith(sfx) for sfx in FORBIDDEN_SUFFIXES):
        raise ValueError(f"Refusing to pack executable or binary loader file: {name}")


def _write_deterministic_zip(zip_path: Path, entries: dict[str, bytes]) -> tuple[int, str]:
    for name in entries:
        _validate_arcname(name)

    zip_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = zip_path.with_name(zip_path.name + ".tmp")
    try:
        with zipfile.ZipFile(tmp_path, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
            for arcname in sorted(entries):
                info = zipfile.ZipInfo(filename=arcname, date_time=FIXED_ZIP_TIME)
                info.compress_type = zipfile.ZIP_DEFLATED
                info.create_system = 3
                info.external_attr = 0o100644 << 16
                zf.writestr(info, entries[arcname])
        with open(tmp_path, "rb") as fh:
            data = fh.read()
            os.fsync(fh.fileno())
        os.replace(tmp_path, zip_path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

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
    _validate_token("version", version)
    _validate_token("steam_build_id", steam_build_id)
    if license_path.is_symlink() or not license_path.is_file():
        raise ValueError(f"Missing or symlinked license file: {license_path}")

    _, manifest_bytes, tables = _load_verified_stage(spec.stage_dir, game_build=game_build)
    entries: dict[str, bytes] = {}

    if spec.layout == "cdumm_vfs":
        for norm, body in tables:
            entries[norm] = body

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
            entries[f"bin64/cdumm/files/{norm}"] = body
        entries["bin64/cdumm/manifest.tsv"] = manifest_bytes

    entries["README.txt"] = _render_readme_txt(
        spec,
        version=version,
        game_build=game_build,
        steam_build_id=steam_build_id,
        table_count=len(tables),
    )
    entries["LICENSE"] = license_path.read_bytes()

    report_path = spec.stage_dir / "BUILD-REPORT.md"
    if report_path.exists() or report_path.is_symlink():
        if report_path.is_symlink() or not report_path.is_file():
            raise ValueError(f"Refusing symlinked BUILD-REPORT.md: {report_path}")
        if not report_path.resolve().is_relative_to(spec.stage_dir.resolve()):
            raise ValueError(f"BUILD-REPORT.md escapes stage root: {report_path}")
        entries["BUILD-REPORT.md"] = report_path.read_bytes()

    checksum_lines = [f"{_sha256_bytes(entries[k])}  {k}" for k in sorted(entries)]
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
    _validate_token("version", version)
    _validate_token("steam_build_id", steam_build_id)

    full_header, _, _ = _load_verified_stage(full_stage_dir, game_build=game_build)
    if tier1_stage_dir is not None:
        tier1_header, _, _ = _load_verified_stage(tier1_stage_dir, game_build=game_build)
        if tier1_header != full_header:
            raise ValueError("full_stage_dir and tier1_stage_dir manifest build headers do not match")

    specs: list[PackageSpec] = [
        PackageSpec(
            variant="full-story-hints",
            archive_name=f"CrimsonDesert-BahasaIndonesia-StoryAndHints-v{version}-build{steam_build_id}.zip",
            display_name="Crimson Desert - Bahasa Indonesia (Story, Hints & Codex)",
            description=(
                "Bahasa Indonesia localization for story dialogue, tutorial hints, quests, "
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
                    "Lightweight Bahasa Indonesia localization for core story and dialogue tables "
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
