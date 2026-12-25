"""Tests for deterministic NexusMods and GitHub Release packaging."""

from __future__ import annotations

import hashlib
import json
import os
import zipfile
from pathlib import Path

import pytest

from cd_id_mod.cli import main as cli_main
from cd_id_mod.codec import (
    CodecError,
    PalocContainer,
    PalocEntry,
    parse_paloc_container,
    serialize_paloc_container,
)
from cd_id_mod.packager import (
    FIXED_ZIP_TIME,
    FORBIDDEN_SUFFIXES,
    _write_deterministic_zip,
    build_release_packages,
)
from cd_id_mod.runtime_installer import KNOWN_SUPPORTED_BUILDS, format_manifest_header


def _make_paloc_bytes(entries: list[PalocEntry]) -> bytes:
    container = PalocContainer(entries=entries, original_bytes=b"", original_payload=b"")
    return serialize_paloc_container(container)


def _create_fake_stage(stage_dir: Path, table_names: list[str], *, game_build: str = "2.07.03") -> None:
    files_dir = stage_dir / "files" / "gamedata" / "stringtable" / "binary__" / "eng"
    files_dir.mkdir(parents=True, exist_ok=True)
    manifest_lines = [format_manifest_header(KNOWN_SUPPORTED_BUILDS[game_build])]
    for idx, name in enumerate(table_names):
        body = _make_paloc_bytes([PalocEntry(tag=10 + idx, reserved=0, key=f"k_{idx}", value=f"Halo {name}")])
        rel = f"gamedata/stringtable/binary__/eng/{name}"
        (stage_dir / "files" / rel).write_bytes(body)
        sha = hashlib.sha256(body).hexdigest()
        manifest_lines.append(f"{rel}\t{rel}\t{len(body)}\t{sha}")
    (stage_dir / "manifest.tsv").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    (stage_dir / "BUILD-REPORT.md").write_text("# Report\n", encoding="utf-8")
    (stage_dir / "build_meta.json").write_text(json.dumps({"build_name": game_build}) + "\n", encoding="utf-8")


def _assert_zip_checksums_valid(zf: zipfile.ZipFile) -> None:
    lines = zf.read("CHECKSUMS-SHA256.txt").decode("utf-8").strip().splitlines()
    checked = {}
    for line in lines:
        sha, name = line.split("  ", 1)
        checked[name] = sha
    expected_names = set(zf.namelist()) - {"CHECKSUMS-SHA256.txt"}
    assert set(checked.keys()) == expected_names
    for name, expected_sha in checked.items():
        assert hashlib.sha256(zf.read(name)).hexdigest() == expected_sha


def test_build_release_packages_layouts_roundtrip_and_determinism(tmp_path: Path) -> None:
    full_stage = tmp_path / "stage_full"
    tier1_stage = tmp_path / "stage_tier1"
    _create_fake_stage(full_stage, ["sequencer.paloc", "ui.paloc"])
    _create_fake_stage(tier1_stage, ["sequencer.paloc"])
    license_file = tmp_path / "LICENSE"
    license_file.write_text("MIT License\n", encoding="utf-8")

    out1 = tmp_path / "out1"
    res1 = build_release_packages(
        version="1.0.0",
        full_stage_dir=full_stage,
        tier1_stage_dir=tier1_stage,
        out_dir=out1,
        license_path=license_file,
    )

    os.utime(license_file, (1_700_000_000, 1_700_000_000))
    out2 = tmp_path / "out2"
    res2 = build_release_packages(
        version="1.0.0",
        full_stage_dir=full_stage,
        tier1_stage_dir=tier1_stage,
        out_dir=out2,
        license_path=license_file,
    )

    assert [a.variant for a in res1.archives] == ["full-story-hints", "story-only", "manual-runtime"]
    assert [a.sha256 for a in res1.archives] == [a.sha256 for a in res2.archives]

    for arc in res1.archives:
        with zipfile.ZipFile(arc.zip_path) as zf:
            _assert_zip_checksums_valid(zf)
            for info in zf.infolist():
                assert info.date_time == FIXED_ZIP_TIME
                assert info.create_system == 3
                assert info.external_attr == (0o100644 << 16)
                assert not info.filename.lower().endswith(tuple(FORBIDDEN_SUFFIXES))

    with zipfile.ZipFile(res1.archives[0].zip_path) as zf:
        names = set(zf.namelist())
        assert "gamedata/stringtable/binary__/eng/sequencer.paloc" in names
        assert "gamedata/stringtable/binary__/eng/ui.paloc" in names
        meta = json.loads(zf.read("modinfo.json").decode("utf-8"))
        assert meta["version"] == "1.0.0"
        assert meta["game_version"] == "2.07.03"
        assert meta["tables"] == ["sequencer.paloc", "ui.paloc"]
        parsed = parse_paloc_container(zf.read("gamedata/stringtable/binary__/eng/sequencer.paloc"))
        assert parsed.entries[0].value == "Halo sequencer.paloc"

    with zipfile.ZipFile(res1.archives[1].zip_path) as zf:
        meta = json.loads(zf.read("modinfo.json").decode("utf-8"))
        assert meta["variant"] == "story-only"
        assert meta["tables"] == ["sequencer.paloc"]

    with zipfile.ZipFile(res1.archives[2].zip_path) as zf:
        names = set(zf.namelist())
        assert "bin64/cdumm/manifest.tsv" in names
        assert "bin64/cdumm/files/gamedata/stringtable/binary__/eng/sequencer.paloc" in names
        assert "modinfo.json" not in names

    checksum_lines = res1.checksums_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(checksum_lines) == 3
    for line, arc in zip(checksum_lines, res1.archives, strict=True):
        expected_sha, filename = line.split("  ", 1)
        assert filename == arc.zip_path.name
        assert expected_sha == hashlib.sha256(arc.zip_path.read_bytes()).hexdigest()


def test_packager_rejects_corrupt_paloc_symlinks_duplicates_and_bad_headers(tmp_path: Path) -> None:
    license_file = tmp_path / "LICENSE"
    license_file.write_text("MIT\n", encoding="utf-8")

    bad_stage = tmp_path / "bad_paloc"
    _create_fake_stage(bad_stage, ["sequencer.paloc"])
    corrupt = b"not-a-valid-paloc-container"
    (bad_stage / "files/gamedata/stringtable/binary__/eng/sequencer.paloc").write_bytes(corrupt)
    sha = hashlib.sha256(corrupt).hexdigest()
    hdr = format_manifest_header(KNOWN_SUPPORTED_BUILDS["2.07.03"])
    (bad_stage / "manifest.tsv").write_text(
        f"{hdr}\n"
        f"gamedata/stringtable/binary__/eng/sequencer.paloc\tgamedata/stringtable/binary__/eng/sequencer.paloc\t{len(corrupt)}\t{sha}\n",
        encoding="utf-8",
    )
    with pytest.raises(CodecError, match="PALOC"):
        build_release_packages(
            version="1.0.0",
            full_stage_dir=bad_stage,
            tier1_stage_dir=None,
            out_dir=tmp_path / "out_corrupt",
            license_path=license_file,
        )

    sym_stage = tmp_path / "sym_report"
    _create_fake_stage(sym_stage, ["sequencer.paloc"])
    secret = tmp_path / "secret.txt"
    secret.write_text("do-not-leak", encoding="utf-8")
    (sym_stage / "BUILD-REPORT.md").unlink()
    (sym_stage / "BUILD-REPORT.md").symlink_to(secret)
    with pytest.raises(ValueError, match=r"symlinked BUILD-REPORT\.md"):
        build_release_packages(
            version="1.0.0",
            full_stage_dir=sym_stage,
            tier1_stage_dir=None,
            out_dir=tmp_path / "out_sym",
            license_path=license_file,
        )

    dup_stage = tmp_path / "dup_manifest"
    _create_fake_stage(dup_stage, ["sequencer.paloc"])
    lines = (dup_stage / "manifest.tsv").read_text(encoding="utf-8").splitlines()
    (dup_stage / "manifest.tsv").write_text("\n".join([*lines, lines[1]]) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate manifest entry"):
        build_release_packages(
            version="1.0.0",
            full_stage_dir=dup_stage,
            tier1_stage_dir=None,
            out_dir=tmp_path / "out_dup",
            license_path=license_file,
        )

    bad_hdr_stage = tmp_path / "bad_hdr"
    _create_fake_stage(bad_hdr_stage, ["sequencer.paloc"])
    lines = (bad_hdr_stage / "manifest.tsv").read_text(encoding="utf-8").splitlines()
    lines[0] = "cdumm-runtime-manifest\tv=1\texe_size=1\tpe_timestamp=0x0\tsize_of_image=0x0\tpaver=00"
    (bad_hdr_stage / "manifest.tsv").write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Manifest header"):
        build_release_packages(
            version="1.0.0",
            full_stage_dir=bad_hdr_stage,
            tier1_stage_dir=None,
            out_dir=tmp_path / "out_hdr",
            license_path=license_file,
        )

    with pytest.raises(ValueError, match="Refusing to pack"):
        _write_deterministic_zip(tmp_path / "bad.zip", {"bin64/WINMM.DLL": b"MZ"})

    with pytest.raises(ValueError, match="Unsafe ZIP"):
        _write_deterministic_zip(tmp_path / "trav.zip", {"../escape.txt": b"x"})

    with pytest.raises(ValueError, match="Unsafe version"):
        build_release_packages(
            version="../1.0.0",
            full_stage_dir=dup_stage,
            tier1_stage_dir=None,
            out_dir=tmp_path / "out_ver",
            license_path=license_file,
        )


def test_cli_package_derives_out_dir_from_version(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    stage = tmp_path / "stage"
    _create_fake_stage(stage, ["sequencer.paloc"])
    lic = tmp_path / "LICENSE"
    lic.write_text("MIT\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    rc = cli_main(
        [
            "package",
            "--version",
            "1.2.3",
            "--full-stage",
            str(stage),
            "--license-file",
            str(lic),
        ]
    )
    assert rc == 0
    expected_dir = tmp_path / "dist" / "releases" / "v1.2.3"
    assert (expected_dir / "RELEASE-CHECKSUMS-SHA256.txt").is_file()
    assert (expected_dir / "CrimsonDesert-BahasaIndonesia-StoryAndHints-v1.2.3-build27471360.zip").is_file()
