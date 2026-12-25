"""Build, round-trip verify, and patch-rebuild the Crimson Desert Bahasa Indonesia runtime bundle."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from cd_id_mod.codec import (
    parse_paloc_container,
    parse_pamt,
    read_game_build_id,
    read_paloc_entry,
    serialize_paloc_container,
)
from cd_id_mod.linter import Glossary, lint_batch_records
from cd_id_mod.pipeline import ExportedBatch, export_pending_batches
from cd_id_mod.runtime_installer import StagedTable, detect_supported_build, stage_runtime_bundle
from cd_id_mod.store import SyncReport, TranslationStore


@dataclass(frozen=True)
class BuildResult:
    build_name: str
    staged_tables: list[StagedTable]
    translated_rows: int
    total_scope_rows: int
    warning_count: int
    report_path: Path


@dataclass(frozen=True)
class RebuildResult:
    sync_report: SyncReport
    pending_batches: list[ExportedBatch]
    build_result: BuildResult | None


def build_runtime_mod(
    store: TranslationStore,
    game_dir: Path,
    tables: list[str],
    glossary: Glossary,
    out_dir: Path,
    *,
    allow_partial: bool = False,
) -> BuildResult:
    """Assemble modified PALOC containers from SQLite, verify round-trip, and stage bundle."""
    build = read_game_build_id(game_dir)
    build_name = detect_supported_build(build)
    if build_name is None:
        raise ValueError(f"Unsupported game build: exe_size={build.exe_size} paver={build.paver_hex}")

    pamt_by_name = {e.basename: e for e in parse_pamt(game_dir / "0020" / "0.pamt", full_paths=True)}
    tables_payload: dict[str, bytes] = {}
    translated_total = 0
    scope_total = 0
    warn_total = 0
    per_table_stats: list[dict[str, object]] = []

    for table_name in tables:
        if table_name not in pamt_by_name:
            raise ValueError(f"Table {table_name} not present in {game_dir}/0020/0.pamt")
        paz_entry = pamt_by_name[table_name]
        stock = read_paloc_entry(paz_entry)

        store_rows = {
            (int(r["tag"]), str(r["key"])): (r["target_id"], str(r["status"]))
            for r in store.fetch_rows(table_name)
        }

        lint_inputs: list[tuple[str, str, str | None]] = []
        t_translated = 0
        t_skipped_ui = 0
        expected_values: list[str] = []

        for rec in stock.entries:
            hit = store_rows.get((rec.tag, rec.key))
            target_id = hit[0] if hit else None
            row_status = hit[1] if hit else "untranslated"
            if row_status == "skipped_ui":
                t_skipped_ui += 1
                expected_values.append(rec.value)
                continue
            scope_total += 1
            if target_id is not None:
                lint_inputs.append((rec.key, rec.value, str(target_id)))
                rec.value = str(target_id)
                t_translated += 1
                translated_total += 1
            elif not allow_partial:
                raise ValueError(f"Untranslated row in {table_name}: key={rec.key}")
            expected_values.append(rec.value)

        findings = lint_batch_records(table_name, lint_inputs, glossary)
        errors = [f for f in findings if f.severity == "error"]
        warns = [f for f in findings if f.severity == "warn"]
        if errors:
            sample = "; ".join(f"{e.key}: {e.detail}" for e in errors[:5])
            raise ValueError(f"Refusing build: {len(errors)} lint error(s) in {table_name} ({sample})")
        warn_total += len(warns)

        new_bytes = serialize_paloc_container(stock)
        # Mandatory round-trip verification before staging
        verified = parse_paloc_container(new_bytes)
        if len(verified.entries) != len(stock.entries):
            raise RuntimeError(f"Round-trip count mismatch in {table_name}")
        for idx, (got_rec, exp_val) in enumerate(zip(verified.entries, expected_values, strict=True)):
            if got_rec.value != exp_val:
                raise RuntimeError(f"Round-trip value mismatch in {table_name} at row {idx}")

        tables_payload[paz_entry.path] = new_bytes
        per_table_stats.append(
            {
                "table": table_name,
                "game_path": paz_entry.path,
                "rows": len(stock.entries),
                "translated": t_translated,
                "skipped_ui": t_skipped_ui,
                "warnings": len(warns),
                "bytes": len(new_bytes),
            }
        )

    staged = stage_runtime_bundle(game_dir, tables_payload, out_dir)

    total_game_tables = len(pamt_by_name)
    report_lines = [
        "# Crimson Desert Bahasa Indonesia Story Mod Build Report",
        "",
        f"- Game build: `{build_name}` (`exe_size={build.exe_size}`, `pe_timestamp=0x{build.pe_timestamp:08X}`)",
        f"- Scope tables modified: **{len(tables)}** of {total_game_tables} (remaining {total_game_tables - len(tables)} UI/item/gameplay tables untouched English)",
        f"- Translated rows: **{translated_total:,} / {scope_total:,}**",
        f"- Lint errors: **0** | Lint warnings: **{warn_total}**",
        "",
        "## Tables included",
        "",
        "| Table | Rows | Translated | Kept English (UI) | Size (bytes) | Warnings |",
        "| :--- | ---: | ---: | ---: | ---: | ---: |",
    ]
    for st in per_table_stats:
        report_lines.append(
            f"| `{st['table']}` | {st['rows']:,} | {st['translated']:,} | {st['skipped_ui']:,} | {st['bytes']:,} | {st['warnings']} |"
        )
    report_lines.extend(
        [
            "",
            "## Install on Linux / Steam Proton",
            "",
            "1. Close Crimson Desert.",
            "2. Run `uv run cd-id-mod install-runtime --stage-dir <this-dir>`.",
            '3. In Steam, open Crimson Desert > Properties > General > Launch Options and set: `WINEDLLOVERRIDES="winmm=n,b" %command%`.',
            "4. Launch the game. Confirm `bin64/cdumm/runtime.log` is created.",
            "5. To rollback cleanly, run `uv run cd-id-mod uninstall-runtime`.",
            "",
        ]
    )
    report_path = out_dir / "BUILD-REPORT.md"
    tmp = report_path.with_name(report_path.name + ".tmp")
    tmp.write_text("\n".join(report_lines), encoding="utf-8")
    os.replace(tmp, report_path)

    meta_path = out_dir / "build_meta.json"
    meta_tmp = meta_path.with_name(meta_path.name + ".tmp")
    meta_tmp.write_text(
        json.dumps(
            {
                "build_name": build_name,
                "translated_rows": translated_total,
                "total_scope_rows": scope_total,
                "tables": per_table_stats,
            },
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    os.replace(meta_tmp, meta_path)

    return BuildResult(
        build_name=build_name,
        staged_tables=staged,
        translated_rows=translated_total,
        total_scope_rows=scope_total,
        warning_count=warn_total,
        report_path=report_path,
    )


def rebuild_for_game_update(
    store: TranslationStore,
    game_dir: Path,
    tables: list[str],
    glossary: Glossary,
    batches_dir: Path,
    out_dir: Path,
    *,
    policies: dict[str, str] | None = None,
) -> RebuildResult:
    """Sync SQLite against a (possibly updated) Steam build and rebuild or export only delta batches."""
    sync_rep = store.sync_from_game(game_dir, tables=tables, policies=policies)
    store.propagate_cross_table_duplicates(tables)
    pending = export_pending_batches(store, tables, batches_dir)
    if pending:
        return RebuildResult(sync_report=sync_rep, pending_batches=pending, build_result=None)
    build_res = build_runtime_mod(store, game_dir, tables, glossary, out_dir, allow_partial=False)
    return RebuildResult(sync_report=sync_rep, pending_batches=[], build_result=build_res)
