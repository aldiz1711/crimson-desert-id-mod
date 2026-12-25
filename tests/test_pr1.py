"""Tests for PR-1: protected-token validator, scene grouper, and idempotent SQLite store."""

from __future__ import annotations

from pathlib import Path

import pytest

from cd_id_mod.grouper import group_into_batches, parse_dialogue_key
from cd_id_mod.store import TranslationStore
from cd_id_mod.tokens import validate_tokens

LIVE_GAME_DIR = Path.home() / ".local/share/Steam/steamapps/common/Crimson Desert"


def test_tokens_preserve_valid_and_reject_corrupt() -> None:
    src = "Beli {StaticInfo:MultiChange:High_Wine:1} seharga {Money:50}.<br/>Lanjut?"
    ok = "Beli {StaticInfo:MultiChange:High_Wine:1} seharga {Money:50}.<br/>Lanjut?"
    assert validate_tokens(src, ok) == []

    bad_tag = "Beli {StaticInfo:MultiChange:High_Wine:1} seharga {Money:50}. Lanjut?"
    assert any("tags mismatch" in e for e in validate_tokens(src, bad_tag))

    bad_brace = "Beli {StaticInfo:MultiChange:High_Wine:2} seharga {Money:50}.<br/>Lanjut?"
    assert any("braces mismatch" in e for e in validate_tokens(src, bad_brace))

    # Label after '#' inside brace may be localized
    src_lbl = "Skill: {StaticInfo:Knowledge:Evade#Evasive Slash}"
    ok_lbl = "Skill: {StaticInfo:Knowledge:Evade#Tebasan Mengelak}"
    assert validate_tokens(src_lbl, ok_lbl) == []


def test_parse_dialogue_keys_and_chronological_grouping() -> None:
    pk1 = parse_dialogue_key("sequencer.paloc", "meetalustain_0030_dlc_player_00104")
    assert pk1.scene_id == "meetalustain_0030"
    assert pk1.speaker == "dlc_player"
    assert pk1.seq_num == 104

    pk2 = parse_dialogue_key("questdialog.paloc", "questdialog_main_01262")
    assert pk2.scene_id == "questdialog_main"
    assert pk2.seq_num == 1262

    # Out-of-order input rows across speakers in the same scene must come out sorted
    rows = [
        (28, "meetalustain_0030_npc_00_00003", "Line three."),
        (28, "other_scene_0001_player_00001", "Other scene."),
        (28, "meetalustain_0030_dlc_player_00001", "Line one."),
        (28, "meetalustain_0030_dlc_player_00002", "Line two."),
    ]
    batches = group_into_batches("sequencer.paloc", rows, max_items=10, max_words=500)
    flat_keys = [it.key for b in batches for it in b.items]
    assert flat_keys == [
        "meetalustain_0030_dlc_player_00001",
        "meetalustain_0030_dlc_player_00002",
        "meetalustain_0030_npc_00_00003",
        "other_scene_0001_player_00001",
    ]


def test_store_idempotent_sync_and_source_change_invalidation(tmp_path: Path) -> None:
    db = tmp_path / "translations.db"
    rows_v1 = [
        (34, "boss_001", "Come back here!"),
        (34, "boss_002", "Running away?"),
        (34, "boss_old", "Obsolete line."),
    ]
    with TranslationStore(db) as store:
        r1 = store.sync_table_rows("stageclosedialog.paloc", rows_v1)
        assert (r1.inserted, r1.unchanged, r1.source_changed, r1.deleted) == (3, 0, 0, 0)

        imp = store.import_translations(
            "stageclosedialog.paloc",
            [("boss_001", "Kembali ke sini!"), ("boss_002", "Mau kabur?")],
            status="locked",
            translator="human",
        )
        assert imp.applied == 2 and not imp.rejected

        # Re-sync identical rows preserves translations and status
        r2 = store.sync_table_rows("stageclosedialog.paloc", rows_v1)
        assert (r2.inserted, r2.unchanged, r2.source_changed, r2.deleted) == (0, 3, 0, 0)

        # Locked row cannot be overwritten without force_locked
        imp2 = store.import_translations(
            "stageclosedialog.paloc",
            [("boss_001", "Teks baru")],
            status="draft",
        )
        assert imp2.skipped_locked == 1 and imp2.applied == 0

        # Simulate Steam patch: boss_001 unchanged, boss_002 changed, boss_old deleted, boss_new added
        rows_v2 = [
            (34, "boss_001", "Come back here!"),
            (34, "boss_002", "Running away already?"),
            (34, "boss_new", "Face me!"),
        ]
        r3 = store.sync_table_rows("stageclosedialog.paloc", rows_v2)
        assert (r3.inserted, r3.unchanged, r3.source_changed, r3.deleted) == (1, 1, 1, 1)

        fetched = {r["key"]: r for r in store.fetch_rows("stageclosedialog.paloc")}
        assert fetched["boss_001"]["status"] == "locked"
        assert fetched["boss_001"]["target_id"] == "Kembali ke sini!"
        assert fetched["boss_002"]["status"] == "untranslated"
        assert fetched["boss_new"]["status"] == "untranslated"
        assert "boss_old" not in fetched

        # Portable gzipped snapshot export & restore (only boss_001 remains translated after boss_002 source changed)
        snap = tmp_path / "snap.jsonl.gz"
        assert store.export_jsonl_gz(snap) == 1

    db2 = tmp_path / "restored.db"
    with TranslationStore(db2) as store2:
        store2.sync_table_rows("stageclosedialog.paloc", rows_v2)
        applied, skipped = store2.load_jsonl_gz(snap)
        assert applied == 1 and skipped == 0
        restored = {r["key"]: r for r in store2.fetch_rows("stageclosedialog.paloc")}
        assert restored["boss_001"]["target_id"] == "Kembali ke sini!"
        assert restored["boss_002"]["target_id"] is None


@pytest.mark.skipif(not (LIVE_GAME_DIR / "0020" / "0.pamt").is_file(), reason="Live game not present")
def test_live_extract_and_group_tier1(tmp_path: Path) -> None:
    db = tmp_path / "live.db"
    tier1 = [
        "sequencer.paloc",
        "questdialog.paloc",
        "narrationdialog.paloc",
        "stageclosedialog.paloc",
        "talktree.paloc",
    ]
    with TranslationStore(db) as store:
        rep = store.sync_from_game(LIVE_GAME_DIR, tables=tier1)
        assert rep.tables_synced == 5
        assert rep.inserted == 40_576
        # Second sync must be 100% unchanged
        rep2 = store.sync_from_game(LIVE_GAME_DIR, tables=tier1)
        assert rep2.unchanged == 40_576 and rep2.inserted == 0

        seq_rows = [(int(r["tag"]), str(r["key"]), str(r["source_en"])) for r in store.fetch_rows("sequencer.paloc")]
        batches = group_into_batches("sequencer.paloc", seq_rows, max_items=220, max_words=2400)
        assert sum(len(b.items) for b in batches) == len(seq_rows)
        assert len({it.key for b in batches for it in b.items}) == len(seq_rows)
