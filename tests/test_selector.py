"""Tests for PR-H1: selective row policies, skipped_ui migration, and new hint tokens."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from cd_id_mod.builder import build_runtime_mod
from cd_id_mod.codec import parse_paloc_container
from cd_id_mod.linter import load_glossary
from cd_id_mod.selector import should_translate
from cd_id_mod.store import TranslationStore
from cd_id_mod.tokens import validate_tokens

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"
LIVE_GAME_DIR = Path.home() / ".local/share/Steam/steamapps/common/Crimson Desert"


def test_selector_policies_separate_hints_from_ui_labels() -> None:
    # ui.paloc: tutorials included, pure menu/item/acronyms excluded
    assert should_translate("hints_ui", "Press {Key:HudQuickSlotPress} to equip it.")
    assert should_translate("hints_ui", "Status ailments such as poison or burns can put you in danger.<br/>Watch out.")
    assert not should_translate("hints_ui", "Research Institutes")
    assert not should_translate("hints_ui", "Small A.T.A.G.")
    assert not should_translate("hints_ui", "Gorthak A.T.A.G. Repair Shop")
    assert not should_translate("hints_ui", "Settings")

    # localstringinfo.paloc: action hints included, short UI/food labels excluded
    assert should_translate("hints_localstring", "Find the Goldleaf censer.")
    assert should_translate("hints_localstring", "Clean [%0#]?")
    assert not should_translate("hints_localstring", "Stow")
    assert not should_translate("hints_localstring", "Reward")
    assert not should_translate("hints_localstring", "Filling Seafood Soup (Seafood)")

    # lookat.paloc: riddles included, body parts excluded
    assert should_translate("hints_lookat", "[{staticInfo:Mission:Test}]<br/>Obtain Titan's armor.")
    assert not should_translate("hints_lookat", "Right Hand")

    # quest.paloc: descriptions and action-verb objectives included, schedule/dev noise excluded
    assert should_translate("hints_quest", "Talk to the farmer")
    assert should_translate("hints_quest", "Defeat the enemies around Fort Windridge")
    assert should_translate("hints_quest", "Dante has been handed over to the constabulary.")
    assert not should_translate("hints_quest", "Schedule - Fort Anvil")
    assert not should_translate("hints_quest", "Demeniss Crime Lv. 4")
    assert not should_translate("hints_quest", "Trading Stall")

    # knowledge.paloc mechanics vs codex
    assert should_translate("hints_knowledge_mechanics", "Press {Key:Key_NorAttack} repeatedly to attack.")
    assert should_translate("hints_knowledge_mechanics", "[Crafting Method]<br/>Tool: Cauldron")
    assert not should_translate("hints_knowledge_mechanics", "Elegant Carmine Leather Armor")
    assert not should_translate("hints_knowledge_mechanics", "A fort conquered by the Black Bears. Originally an outpost.")
    assert should_translate("hints_knowledge_codex", "A fort conquered by the Black Bears. Originally an outpost.")
    assert not should_translate("hints_knowledge_codex", "Elegant Carmine Leather Armor")


def test_tokens_validate_hint_placeholders() -> None:
    src = "Press {Key:Key_Skill_2} and {Interaction:Talk} for {|Param1|}% ({Param2}) [%0#] {emoji:star}<br/>Next"
    ok = "Tekan {Key:Key_Skill_2} dan {Interaction:Talk} untuk {|Param1|}% ({Param2}) [%0#] {emoji:star}<br/>Lanjut"
    assert validate_tokens(src, ok) == []

    bad_pct = "Tekan {Key:Key_Skill_2} dan {Interaction:Talk} untuk {|Param1|}% ({Param2}) [%0] {emoji:star}<br/>Lanjut"
    assert any("pcts mismatch" in e for e in validate_tokens(src, bad_pct))


def test_store_migrates_old_schema_and_widens_policy_safely(tmp_path: Path) -> None:
    db = tmp_path / "legacy.db"
    # Create legacy schema without skipped_ui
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
        INSERT INTO entries VALUES ('sequencer.paloc', 28, 'k1', 0, 'Hello.', 'abc', 'Halo.', 'draft', 't', NULL, '2026-01-01');
        """
    )
    conn.commit()
    conn.close()

    with TranslationStore(db) as store:
        # Existing Tier 1 row survived migration intact
        seq = store.fetch_rows("sequencer.paloc")
        assert len(seq) == 1 and seq[0]["target_id"] == "Halo."

        # Sync mixed table under narrow policy
        krows = [
            (9, "1", "Press {Key:Key_Jump} to leap."),
            (9, "2", "A fort conquered by the Black Bears in ancient times."),
            (9, "3", "Abyss Nexus"),
        ]
        store.sync_table_rows("knowledge.paloc", krows, policy="hints_knowledge_mechanics")
        by_k = {r["key"]: r["status"] for r in store.fetch_rows("knowledge.paloc")}
        assert by_k == {"1": "untranslated", "2": "skipped_ui", "3": "skipped_ui"}

        # Translate row 1, then widen policy to codex -> row 2 transitions to untranslated, row 1 stays draft, row 3 stays skipped_ui
        store.import_translations("knowledge.paloc", [("1", "Tekan {Key:Key_Jump} untuk melompat.")])
        store.sync_table_rows("knowledge.paloc", krows, policy="hints_knowledge_codex")
        by_k2 = {r["key"]: r["status"] for r in store.fetch_rows("knowledge.paloc")}
        assert by_k2 == {"1": "draft", "2": "untranslated", "3": "skipped_ui"}

        # Cross-table dedup reuses exact match
        store.sync_table_rows("ui.paloc", [(25, "u1", "Press {Key:Key_Jump} to leap.")], policy="hints_ui")
        copied = store.propagate_cross_table_duplicates(["ui.paloc"])
        assert copied == 1
        assert store.fetch_rows("ui.paloc")[0]["target_id"] == "Tekan {Key:Key_Jump} untuk melompat."
