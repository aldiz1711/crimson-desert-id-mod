"""Tests for PR-H1: selective row policies, atomic skipped_ui migration, and hint tokens."""

from __future__ import annotations

import argparse
import sqlite3
from pathlib import Path

import pytest

from cd_id_mod.builder import build_runtime_mod
from cd_id_mod.cli import _resolve_policies
from cd_id_mod.codec import parse_paloc_container, parse_pamt, read_paloc_entry
from cd_id_mod.linter import load_glossary
from cd_id_mod.selector import should_translate
from cd_id_mod.store import TranslationStore
from cd_id_mod.tokens import validate_tokens

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"
LIVE_GAME_DIR = Path.home() / ".local/share/Steam/steamapps/common/Crimson Desert"


def test_selector_policies_separate_hints_from_ui_labels() -> None:
    assert should_translate("hints_ui", "Press {Key:HudQuickSlotPress} to equip it.")
    assert should_translate("hints_ui", "Status ailments such as poison or burns can put you in danger.<br/>Watch out.")
    assert not should_translate("hints_ui", "Research Institutes")
    assert not should_translate("hints_ui", "Small A.T.A.G.")
    assert not should_translate("hints_ui", "Gorthak A.T.A.G. Repair Shop")
    assert not should_translate("hints_ui", "Settings")

    assert should_translate("hints_localstring", "Find the Goldleaf censer.")
    assert should_translate("hints_localstring", "Clean [%0#]?")
    assert should_translate("hints_localstring", 'Complete the quest "A Vengeful Spirit at Sea."')
    assert not should_translate("hints_localstring", "Stow")
    assert not should_translate("hints_localstring", "Reward")
    assert not should_translate("hints_localstring", "Filling Seafood Soup (Seafood)")

    assert should_translate("hints_lookat", "[{staticInfo:Mission:Test}]<br/>Obtain Titan's armor.")
    assert not should_translate("hints_lookat", "Right Hand")

    assert should_translate("hints_quest", "Talk to the farmer")
    assert should_translate("hints_quest", "Defeat the enemies around Fort Windridge")
    assert should_translate("hints_quest", "Dante has been handed over to the constabulary.")
    assert not should_translate("hints_quest", "Schedule - Fort Anvil")
    assert not should_translate("hints_quest", "Demeniss Crime Lv. 4")
    assert not should_translate("hints_quest", "Trading Stall")

    assert should_translate("hints_knowledge_mechanics", "Press {Key:Key_NorAttack} repeatedly to attack.")
    assert should_translate("hints_knowledge_mechanics", "[Crafting Method]<br/>Tool: Cauldron")
    assert not should_translate("hints_knowledge_mechanics", "Elegant Carmine Leather Armor")
    assert not should_translate("hints_knowledge_mechanics", "A fort conquered by the Black Bears. Originally an outpost.")
    assert should_translate("hints_knowledge_codex", "A fort conquered by the Black Bears. Originally an outpost.")
    assert not should_translate("hints_knowledge_codex", "Elegant Carmine Leather Armor")


def test_tokens_validate_hint_placeholders_and_bare_percent_hash() -> None:
    src = "Press {Key:Key_Skill_2} and {Interaction:Talk} for {|Param1|}% ({Param2}) [%0#] %# {emoji:star}<br/>Next"
    ok = "Tekan {Key:Key_Skill_2} dan {Interaction:Talk} untuk {|Param1|}% ({Param2}) [%0#] %# {emoji:star}<br/>Lanjut"
    assert validate_tokens(src, ok) == []

    bad_pct = "Tekan {Key:Key_Skill_2} dan {Interaction:Talk} untuk {|Param1|}% ({Param2}) [%0#] {emoji:star}<br/>Lanjut"
    assert any("pcts mismatch" in e for e in validate_tokens(src, bad_pct))


def test_cli_resolve_policies_preserves_scope_when_tables_filter_given() -> None:
    args = argparse.Namespace(
        scope=str(CONFIG_DIR / "scope_hints_core.json"),
        tables="ui.paloc,custom.paloc",
    )
    resolved = _resolve_policies(args)
    assert resolved == {"ui.paloc": "hints_ui", "custom.paloc": "all"}


def test_store_migrates_old_schema_preserving_indexes_and_policy_transitions(tmp_path: Path) -> None:
    db = tmp_path / "legacy.db"
    conn = sqlite3.connect(str(db))
    conn.executescript(
        """
        CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE entries (
            table_name TEXT NOT NULL,
            tag INTEGER NOT NULL,
            key TEXT NOT NULL,
            row_order INTEGER NOT NULL,
            source_en TEXT NOT NULL,
            source_sha256 TEXT NOT NULL,
            target_id TEXT,
            status TEXT NOT NULL CHECK(status IN ('untranslated', 'draft', 'audited', 'locked')),
            translator TEXT,
            notes TEXT,
            updated_at TEXT NOT NULL,
            PRIMARY KEY (table_name, tag, key)
        );
        CREATE INDEX idx_entries_table_status ON entries(table_name, status);
        CREATE INDEX idx_entries_table_order ON entries(table_name, row_order);
        CREATE INDEX idx_entries_source_sha ON entries(source_sha256);
        INSERT INTO entries VALUES ('sequencer.paloc', 28, 'k1', 0, 'Hello.', 'abc', 'Halo.', 'draft', 't', NULL, '2026-01-01');
        """
    )
    conn.commit()
    conn.close()

    with TranslationStore(db) as store:
        # All 3 secondary indexes must still exist on entries immediately after migration
        indexes = {
            str(r["name"])
            for r in store.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' AND tbl_name='entries'"
            )
        }
        assert {"idx_entries_table_status", "idx_entries_table_order", "idx_entries_source_sha"} <= indexes

        seq = store.fetch_rows("sequencer.paloc")
        assert len(seq) == 1 and seq[0]["target_id"] == "Halo."

        krows = [
            (9, "1", "Press {Key:Key_Jump} to leap."),
            (9, "2", "A fort conquered by the Black Bears in ancient times."),
            (9, "3", "Abyss Nexus"),
        ]
        store.sync_table_rows("knowledge.paloc", krows, policy="hints_knowledge_codex")
        store.import_translations(
            "knowledge.paloc",
            [
                ("1", "Tekan {Key:Key_Jump} untuk melompat."),
                ("2", "Benteng yang ditaklukkan Black Bears pada masa silam."),
            ],
        )
        snap = tmp_path / "full.jsonl.gz"
        assert store.export_jsonl_gz(snap, tables=["knowledge.paloc"]) == 2

        # Narrowing policy hides row 2 as skipped_ui without losing its target_id
        store.sync_table_rows("knowledge.paloc", krows, policy="hints_knowledge_mechanics")
        by_k_narrow = {r["key"]: r["status"] for r in store.fetch_rows("knowledge.paloc")}
        assert by_k_narrow == {"1": "draft", "2": "skipped_ui", "3": "skipped_ui"}

        # Loading broader snapshot must NOT promote skipped_ui rows
        applied, skipped = store.load_jsonl_gz(snap)
        assert applied == 1 and skipped == 1
        assert {r["key"]: r["status"] for r in store.fetch_rows("knowledge.paloc")} == {
            "1": "draft",
            "2": "skipped_ui",
            "3": "skipped_ui",
        }

        # Widening policy back restores row 2 cleanly to draft
        store.sync_table_rows("knowledge.paloc", krows, policy="hints_knowledge_codex")
        assert {r["key"]: r["status"] for r in store.fetch_rows("knowledge.paloc")} == {
            "1": "draft",
            "2": "draft",
            "3": "skipped_ui",
        }

        store.sync_table_rows("ui.paloc", [(25, "u1", "Press {Key:Key_Jump} to leap.")], policy="hints_ui")
        assert store.propagate_cross_table_duplicates(["ui.paloc"]) == 1
        assert store.fetch_rows("ui.paloc")[0]["target_id"] == "Tekan {Key:Key_Jump} untuk melompat."


@pytest.mark.skipif(not (LIVE_GAME_DIR / "0020" / "0.pamt").is_file(), reason="Live game not present")
def test_build_preserves_skipped_ui_rows_in_stock_english(tmp_path: Path) -> None:
    db = tmp_path / "mixed_build.db"
    glossary = load_glossary(CONFIG_DIR / "glossary.toml")
    pamt_by_name = {e.basename: e for e in parse_pamt(LIVE_GAME_DIR / "0020" / "0.pamt", full_paths=True)}
    stock = read_paloc_entry(pamt_by_name["gameadvice.paloc"])
    stock_by_key = {r.key: r.value for r in stock.entries}

    with TranslationStore(db) as store:
        store.sync_from_game(
            LIVE_GAME_DIR,
            tables=["gameadvice.paloc"],
            policies={"gameadvice.paloc": "hints_gameadvice"},
        )
        rows = store.fetch_rows("gameadvice.paloc")
        skipped_keys = {str(r["key"]) for r in rows if str(r["status"]) == "skipped_ui"}
        assert len(skipped_keys) == 8
        # Translate only non-skipped rows while preserving tokens
        import re

        trans = []
        for i, r in enumerate(rows):
            if str(r["status"]) == "skipped_ui":
                continue
            src = str(r["source_en"])
            toks = re.findall(r"\{[^}]+\}|<[^>]+>", src)
            trans.append((str(r["key"]), f"Petunjuk uji nomor {i} " + " ".join(toks)))
        rep = store.import_translations("gameadvice.paloc", trans, status="audited")
        assert not rep.rejected

        out_dir = tmp_path / "dist"
        res = build_runtime_mod(store, LIVE_GAME_DIR, ["gameadvice.paloc"], glossary, out_dir)
        assert res.translated_rows == len(rows) - len(skipped_keys)

        built = parse_paloc_container(
            (out_dir / "files/gamedata/stringtable/binary__/eng/gameadvice.paloc").read_bytes()
        )
        for rec in built.entries:
            if rec.key in skipped_keys:
                assert rec.value == stock_by_key[rec.key]
            else:
                assert rec.value.startswith("Petunjuk uji nomor ")
