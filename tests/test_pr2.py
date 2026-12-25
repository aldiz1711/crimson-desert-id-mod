"""Tests for PR-2: glossary loader and deterministic quality linter."""

from __future__ import annotations

from pathlib import Path

from cd_id_mod.linter import lint_entry, load_glossary

CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"


def test_load_glossary_and_clean_entry_passes() -> None:
    g = load_glossary(CONFIG_DIR / "glossary.toml")
    assert "Pywel" in g.keep_nouns
    assert g.terms["Armor"] == "zirah"

    findings = lint_entry(
        "sequencer.paloc",
        "meetalustain_0030_dlc_player_00104",
        "And as for the Greymanes... don't count us out just yet.",
        "Dan soal para Greymanes... jangan coret kami dulu.",
        g,
    )
    assert findings == []


def test_linter_catches_tokens_untranslated_markers_and_leaks() -> None:
    g = load_glossary(CONFIG_DIR / "glossary.toml")

    f_tok = lint_entry("narrationdialog.paloc", "k1", "Line 1<br/>Line 2", "Baris 1 Baris 2", g)
    assert any(f.rule == "token_integrity" and f.severity == "error" for f in f_tok)

    f_copy = lint_entry(
        "sequencer.paloc",
        "k2",
        "We must reclaim and return to our homeland now.",
        "We must reclaim and return to our homeland now.",
        g,
    )
    assert any(f.rule == "untranslated_copy" and f.severity == "error" for f in f_copy)

    f_mark = lint_entry("sequencer.paloc", "k3", "Hello friend.", "Halo ZXQ teman.", g)
    assert any(f.rule == "forbidden_marker" and f.severity == "error" for f in f_mark)

    f_noun = lint_entry(
        "sequencer.paloc",
        "k4",
        "Kliff traveled across Pywel with the Greymanes.",
        "Pemuda itu berkelana jauh bersama pasukannya.",
        g,
    )
    assert any(f.rule == "proper_noun_dropped" for f in f_noun)

    f_leak = lint_entry(
        "sequencer.paloc",
        "k5",
        "You should go there before they find out about this place.",
        "You should go there before they find out about this tempat.",
        g,
    )
    assert any(f.rule == "english_leak" and f.severity == "error" for f in f_leak)

    f_stut = lint_entry(
        "sequencer.paloc",
        "k6",
        "We will protect the village together.",
        "Kita akan akan melindungi desa ini bersama.",
        g,
    )
    assert any(f.rule == "repeated_word" for f in f_stut)

    # Line-break separated section heading + item name must not trigger repeated_word
    f_heading = lint_entry(
        "narrationdialog.paloc",
        "k7",
        "- Cannons<br/>Rhinard Cannon",
        "- Meriam<br/>Meriam Rhinard",
        g,
    )
    assert not any(f.rule == "repeated_word" for f in f_heading)
