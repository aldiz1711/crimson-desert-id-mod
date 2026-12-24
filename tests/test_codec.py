"""Tests for PAMT, PALOC 2.07 codec, and runtime staging/install."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from cd_id_mod.codec import (
    CodecError,
    PalocContainer,
    PalocEntry,
    chacha20_crypt,
    parse_paloc_container,
    parse_paloc_stream,
    parse_pamt,
    read_game_build_id,
    read_paloc_entry,
    serialize_paloc_container,
    serialize_paloc_stream,
)
from cd_id_mod.runtime_installer import (
    detect_supported_build,
    install_runtime_bundle,
    stage_runtime_bundle,
    uninstall_runtime_bundle,
)

LIVE_GAME_DIR = Path.home() / ".local/share/Steam/steamapps/common/Crimson Desert"


def test_paloc_stream_roundtrip_and_utf8() -> None:
    entries = [
        PalocEntry(tag=28, reserved=0, key="scene_0001", value="Halo dunia Pywel!<br/>Baris dua."),
        PalocEntry(tag=28, reserved=0, key="scene_0002", value="Harga: {Money:100} koin"),
    ]
    raw = serialize_paloc_stream(entries)
    parsed = parse_paloc_stream(raw)
    assert parsed == entries


def test_paloc_stream_rejects_bad_trailer() -> None:
    raw = serialize_paloc_stream([PalocEntry(28, 0, "k1", "v1")])
    corrupted = raw[:-4] + b"\x05\x00\x00\x00"
    with pytest.raises(CodecError, match="trailer"):
        parse_paloc_stream(corrupted)


def test_paloc_container_roundtrip_and_unchanged_identity() -> None:
    entries = [PalocEntry(34, 0, "boss_001", "Jangan lari!")]
    dummy = PalocContainer(entries=entries, original_bytes=b"", original_payload=b"")
    packed = serialize_paloc_container(dummy)
    parsed = parse_paloc_container(packed)
    assert parsed.entries == entries
    assert serialize_paloc_container(parsed) == packed

    parsed.entries[0].value = "Jangan pernah lari dari takdirmu!"
    repacked = serialize_paloc_container(parsed)
    assert repacked != packed
    reparsed = parse_paloc_container(repacked)
    assert reparsed.entries[0].value == "Jangan pernah lari dari takdirmu!"


def test_chacha20_symmetric() -> None:
    sample = b"paloc" + b"\x00" * 100
    enc = chacha20_crypt(sample, "sequencer.paloc")
    assert enc != sample
    assert chacha20_crypt(enc, "SEQUENCER.PALOC") == sample


@pytest.mark.skipif(not (LIVE_GAME_DIR / "0020" / "0.pamt").is_file(), reason="Live game not present")
def test_live_game_all_45_tables_and_runtime_stage(tmp_path: Path) -> None:
    build = read_game_build_id(LIVE_GAME_DIR)
    assert detect_supported_build(build) == "2.07.03"

    entries = parse_pamt(LIVE_GAME_DIR / "0020" / "0.pamt", full_paths=True)
    assert len(entries) == 45

    total_rows = 0
    by_name = {e.basename: e for e in entries}
    for entry in entries:
        container = read_paloc_entry(entry)
        assert serialize_paloc_container(container) == container.original_bytes
        total_rows += len(container.entries)
    assert total_rows == 222_629

    # Modify one small table and verify staging + install/uninstall on a mock game dir
    stage_entry = by_name["stageclosedialog.paloc"]
    c = read_paloc_entry(stage_entry)
    c.entries[0].value = "Tidak... kembali ke sini..."
    mod_bytes = serialize_paloc_container(c)
    assert parse_paloc_container(mod_bytes).entries[0].value == "Tidak... kembali ke sini..."

    stage_dir = tmp_path / "stage"
    staged = stage_runtime_bundle(LIVE_GAME_DIR, {stage_entry.path: mod_bytes}, stage_dir)
    assert len(staged) == 1
    assert staged[0].sha256 == hashlib.sha256(mod_bytes).hexdigest()
    manifest_text = (stage_dir / "manifest.tsv").read_text(encoding="utf-8")
    assert "cdumm-runtime-manifest\tv=1\texe_size=326183832" in manifest_text
    assert stage_entry.path in manifest_text

    # Mock install & uninstall without touching real game_dir
    mock_game = tmp_path / "mock_game"
    (mock_game / "bin64").mkdir(parents=True)
    (mock_game / "bin64" / "CrimsonDesert.exe").write_bytes(b"MZ")
    mock_vendor = tmp_path / "vendor"
    mock_vendor.mkdir()
    (mock_vendor / "winmm.dll").write_bytes(b"WINMM")
    (mock_vendor / "CdummRuntime.asi").write_bytes(b"ASI")

    actions = install_runtime_bundle(mock_game, stage_dir, mock_vendor)
    assert actions["winmm.dll"] == "installed"
    assert actions["CdummRuntime.asi"] == "installed"
    assert (mock_game / "bin64" / "cdumm" / "manifest.tsv").is_file()
    assert (mock_game / "bin64" / "cdumm" / "files" / stage_entry.path).read_bytes() == mod_bytes

    un = uninstall_runtime_bundle(mock_game, remove_loader=True)
    assert un["manifest.tsv"] == "removed"
    assert not (mock_game / "bin64" / "cdumm" / "manifest.tsv").exists()
    assert not (mock_game / "bin64" / "cdumm" / "files").exists()
    assert not (mock_game / "bin64" / "CdummRuntime.asi").exists()
