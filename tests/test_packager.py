"""Tests for deterministic NexusMods and GitHub Release packaging."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

import pytest

from cd_id_mod.codec import PalocContainer, PalocEntry, parse_paloc_container, serialize_paloc_container
from cd_id_mod.packager import FORBIDDEN_SUFFIXES, _write_deterministic_zip, build_release_packages


def _make_paloc_bytes(entries: list[PalocEntry]) -> bytes:
    container = PalocContainer(entries=entries, original_bytes=b"", original_payload=b"")
    return serialize_paloc_container(container)


def _create_fake_stage(stage_dir: Path, table_names: list[str]) -> None:
    files_dir = stage_dir / "files" / "gamedata" / "stringtable" / "binary__" / "eng"
    files_dir.mkdir(parents=True, exist_ok=True)
    manifest_lines = [
        "cdumm-runtime-manifest\tv=1\texe_size=326183832\tpe_timestamp=0x6B2386B5\tsize_of_image=0x13C1F000\tpaver=deadbeef"
    ]
    for idx, name in enumerate(table_names):
        body = _make_paloc_bytes([PalocEntry(tag=10 + idx, reserved=0, key=f"k_{idx}", value=f"Halo {name}")])
        rel = f"gamedata/stringtable/binary__/eng/{name}"
        (stage_dir / "files" / rel).write_bytes(body)
        sha = hashlib.sha256(body).hexdigest()
        manifest_lines.append(f"{rel}\t{rel}\t{len(body)}\t{sha}")
    (stage_dir / "manifest.tsv").write_text("\n".join(manifest_lines) + "\n", encoding="utf-8")
    (stage_dir / "BUILD-REPORT.md").write_text("# Report\n", encoding="utf-8")


def test_build_release_packages_layouts_roundtrip_and_determinism(tmp_path: Path) -> None:
    full_stage = tmp_path / "stage_full"
    tier1_stage = tmp_path / "stage_tier1"
    _create_fake_stage(full_stage, ["sequencer.paloc", "ui.paloc"])
    _create_fake_stage(tier1_stage, ["sequencer.paloc"])
    license_file = tmp_path / "LICENSE"
    license_file.write_text("MIT License\n", encoding="utf-8")

    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"
    res1 = build_release_packages(
        version="1.0.0",
        full_stage_dir=full_stage,
        tier1_stage_dir=tier1_stage,
        out_dir=out1,
        license_path=license_file,
    )
    res2 = build_release_packages(
        version="1.0.0",
        full_stage_dir=full_stage,
        tier1_stage_dir=tier1_stage,
        out_dir=out2,
        license_path=license_file,
    )

    assert [a.variant for a in res1.archives] == ["full-story-hints", "story-only", "manual-runtime"]
    assert [a.sha256 for a in res1.archives] == [a.sha256 for a in res2.archives]

    full_zip = res1.archives[0].zip_path
    with zipfile.ZipFile(full_zip) as zf:
        names = set(zf.namelist())
        assert "gamedata/stringtable/binary__/eng/sequencer.paloc" in names
        assert "gamedata/stringtable/binary__/eng/ui.paloc" in names
        assert {"modinfo.json", "README.txt", "LICENSE", "BUILD-REPORT.md", "CHECKSUMS-SHA256.txt"}.issubset(names)
        assert not any(n.lower().endswith(tuple(FORBIDDEN_SUFFIXES)) for n in names)

        meta = json.loads(zf.read("modinfo.json").decode("utf-8"))
        assert meta["version"] == "1.0.0"
        assert meta["game_version"] == "2.07.03"
        assert meta["tables"] == ["sequencer.paloc", "ui.paloc"]

        parsed = parse_paloc_container(zf.read("gamedata/stringtable/binary__/eng/sequencer.paloc"))
        assert parsed.entries[0].value == "Halo sequencer.paloc"

    manual_zip = res1.archives[2].zip_path
    with zipfile.ZipFile(manual_zip) as zf:
        names = set(zf.namelist())
        assert "bin64/cdumm/manifest.tsv" in names
        assert "bin64/cdumm/files/gamedata/stringtable/binary__/eng/sequencer.paloc" in names
        assert "modinfo.json" not in names
        assert not any(n.lower().endswith(tuple(FORBIDDEN_SUFFIXES)) for n in names)

    checksum_lines = res1.checksums_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(checksum_lines) == 3
    for line, arc in zip(checksum_lines, res1.archives, strict=True):
        expected_sha, filename = line.split("  ", 1)
        assert filename == arc.zip_path.name
        assert expected_sha == hashlib.sha256(arc.zip_path.read_bytes()).hexdigest()


def test_packager_rejects_corrupt_paloc_and_executable_binaries(tmp_path: Path) -> None:
    bad_stage = tmp_path / "bad_stage"
    _create_fake_stage(bad_stage, ["sequencer.paloc"])
    paloc_file = bad_stage / "files/gamedata/stringtable/binary__/eng/sequencer.paloc"
    corrupt = b"not-a-valid-paloc-container"
    paloc_file.write_bytes(corrupt)
    sha = hashlib.sha256(corrupt).hexdigest()
    (bad_stage / "manifest.tsv").write_text(
        "cdumm-runtime-manifest\tv=1\n"
        f"gamedata/stringtable/binary__/eng/sequencer.paloc\tgamedata/stringtable/binary__/eng/sequencer.paloc\t{len(corrupt)}\t{sha}\n",
        encoding="utf-8",
    )
    license_file = tmp_path / "LICENSE"
    license_file.write_text("MIT\n", encoding="utf-8")

    with pytest.raises(Exception, match="PALOC"):
        build_release_packages(
            version="1.0.0",
            full_stage_dir=bad_stage,
            tier1_stage_dir=None,
            out_dir=tmp_path / "out",
            license_path=license_file,
        )

    with pytest.raises(ValueError, match="Refusing to pack"):
        _write_deterministic_zip(tmp_path / "bad.zip", {"bin64/winmm.dll": b"MZ"})
