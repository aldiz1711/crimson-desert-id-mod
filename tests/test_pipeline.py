"""Tests for PR-3 and PR-5: batch export/import, build round-trip, and patch rebuild."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from cd_id_mod.builder import build_runtime_mod, rebuild_for_game_update
from cd_id_mod.codec import parse_paloc_container
from cd_id_mod.linter import load_glossary
from cd_id_mod.pipeline import audit_store, export_pending_batches, import_batch_file, validate_batch_output
from cd_id_mod.store import TranslationStore

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_DIR = REPO_ROOT / "config"
LIVE_GAME_DIR = Path.home() / ".local/share/Steam/steamapps/common/Crimson Desert"


def test_export_validate_import_and_dedup_roundtrip(tmp_path: Path) -> None:
    db = tmp_path / "t.db"
    glossary = load_glossary(CONFIG_DIR / "glossary.toml")
    rows = [
        (34, "boss_001", "Come back here!"),
        (34, "boss_002", "Come back here!"),  # duplicate source
        (34, "boss_003", "Running away?<br/>Coward!"),
    ]
    with TranslationStore(db) as store:
        store.sync_table_rows("stageclosedialog.paloc", rows)
        batches = export_pending_batches(store, ["stageclosedialog.paloc"], tmp_path / "batches")
        assert len(batches) == 1
        assert batches[0].item_count == 2  # deduped identical source

        in_data = json.loads(batches[0].in_path.read_text(encoding="utf-8"))
        out_path = tmp_path / "batches" / f"{batches[0].batch_id}.out.json"
        out_data = {
            "batch_id": in_data["batch_id"],
            "table_name": in_data["table_name"],
            "translations": {
                "boss_001": "Kembali ke sini!",
                "boss_003": "Mau kabur?<br/>Pengecut!",
            },
        }
        out_path.write_text(json.dumps(out_data, ensure_ascii=False), encoding="utf-8")

        val, rep, dups = import_batch_file(store, batches[0].in_path, out_path, glossary)
        assert val.ok
        assert rep is not None and rep.applied == 2
        assert dups == 1  # boss_002 auto-propagated

        # Exporting again should produce 0 pending batches and clear stale batch files
        assert export_pending_batches(store, ["stageclosedialog.paloc"], tmp_path / "batches") == []
        assert list((tmp_path / "batches").glob("stageclosedialog_*.json")) == []


def test_non_string_translation_rejected_and_empty_audit_fails(tmp_path: Path) -> None:
    db = tmp_path / "empty.db"
    glossary = load_glossary(CONFIG_DIR / "glossary.toml")
    with TranslationStore(db) as store:
        empty_findings = audit_store(store, ["stageclosedialog.paloc"], glossary)
        assert any(f.rule == "empty_table" and f.severity == "error" for f in empty_findings)

    in_path = tmp_path / "b.in.json"
    out_path = tmp_path / "b.out.json"
    in_path.write_text(
        json.dumps({"batch_id": "b", "table_name": "stageclosedialog.paloc", "items": [{"key": "k1", "en": "Hello"}]}),
        encoding="utf-8",
    )
    out_path.write_text(
        json.dumps({"batch_id": "b", "table_name": "stageclosedialog.paloc", "translations": {"k1": None}}),
        encoding="utf-8",
    )
    val = validate_batch_output(in_path, out_path, glossary)
    assert not val.ok
    assert any(e.rule == "invalid_value_type" for e in val.errors)


@pytest.mark.skipif(not (LIVE_GAME_DIR / "0020" / "0.pamt").is_file(), reason="Live game not present")
def test_live_build_and_rebuild_single_table(tmp_path: Path) -> None:
    db = tmp_path / "live_build.db"
    glossary = load_glossary(CONFIG_DIR / "glossary.toml")
    with TranslationStore(db) as store:
        store.sync_from_game(LIVE_GAME_DIR, tables=["stageclosedialog.paloc"])
        rows = store.fetch_rows("stageclosedialog.paloc")
        fixed = []
        for i, r in enumerate(rows):
            src = str(r["source_en"])
            br_count = src.count("<br/>")
            if br_count:
                fixed.append((str(r["key"]), "<br/>".join(f"Uji baris {i} bagian {j}" for j in range(br_count + 1))))
            else:
                fixed.append((str(r["key"]), f"Uji dialog bos nomor {i}."))
        store.import_translations("stageclosedialog.paloc", fixed, status="audited")

        out_dir = tmp_path / "dist"
        res = build_runtime_mod(store, LIVE_GAME_DIR, ["stageclosedialog.paloc"], glossary, out_dir)
        assert res.translated_rows == len(rows)
        paloc_file = out_dir / "files" / "gamedata/stringtable/binary__/eng/stageclosedialog.paloc"
        parsed = parse_paloc_container(paloc_file.read_bytes())
        assert len(parsed.entries) == len(rows)
        assert parsed.entries[0].value == fixed[0][1]

        # Rebuild against same live game should report 0 delta and build cleanly
        reb = rebuild_for_game_update(
            store, LIVE_GAME_DIR, ["stageclosedialog.paloc"], glossary, tmp_path / "delta", tmp_path / "dist2"
        )
        assert reb.pending_batches == []
        assert reb.build_result is not None
        assert reb.sync_report.unchanged == len(rows)
