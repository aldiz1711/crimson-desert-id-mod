"""Batch export, validation, import, and audit-queue pipeline for subagent translation."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from cd_id_mod.grouper import group_into_batches
from cd_id_mod.linter import Glossary, LintFinding, lint_batch_records
from cd_id_mod.store import EntryStatus, ImportReport, TranslationStore


@dataclass(frozen=True)
class ExportedBatch:
    batch_id: str
    table_name: str
    in_path: Path
    item_count: int
    word_count: int


@dataclass(frozen=True)
class BatchValidation:
    batch_id: str
    table_name: str
    missing_keys: list[str]
    extra_keys: list[str]
    errors: list[LintFinding]
    warnings: list[LintFinding]

    @property
    def ok(self) -> bool:
        return not self.missing_keys and not self.extra_keys and not self.errors


def load_scope(scope_path: Path) -> list[str]:
    data = json.loads(scope_path.read_text(encoding="utf-8"))
    tables = data.get("tables")
    if not isinstance(tables, list) or not all(isinstance(x, str) for x in tables):
        raise ValueError(f"Invalid scope file: {scope_path}")
    return tables


def _write_json_atomic(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def export_pending_batches(
    store: TranslationStore,
    tables: list[str],
    out_dir: Path,
    *,
    max_items: int = 200,
    max_words: int = 2400,
    dedup_source: bool = True,
) -> list[ExportedBatch]:
    """Export untranslated entries into chronological scene batches for subagents."""
    out_dir.mkdir(parents=True, exist_ok=True)
    exported: list[ExportedBatch] = []

    for table_name in tables:
        prefix = table_name.removesuffix(".paloc")
        for stale in list(out_dir.glob(f"{prefix}_*.in.json")) + list(out_dir.glob(f"{prefix}_*.out.json")):
            stale.unlink(missing_ok=True)

        pending_rows = store.fetch_rows(table_name, statuses=("untranslated",))
        if not pending_rows:
            continue

        seen_sha: set[str] = set()
        selected: list[tuple[int, str, str]] = []
        for r in pending_rows:
            sha = str(r["source_sha256"])
            if dedup_source and sha in seen_sha:
                continue
            seen_sha.add(sha)
            selected.append((int(r["tag"]), str(r["key"]), str(r["source_en"])))

        batches = group_into_batches(
            table_name,
            selected,
            max_items=max_items,
            max_words=max_words,
        )
        for batch in batches:
            in_path = out_dir / f"{batch.batch_id}.in.json"
            payload = {
                "batch_id": batch.batch_id,
                "table_name": batch.table_name,
                "context_before": [
                    {"speaker": spk, "key": k, "en": txt}
                    for spk, k, txt in batch.context_before
                ],
                "items": [
                    {
                        "key": it.key,
                        "scene": it.scene_id,
                        "speaker": it.speaker,
                        "en": it.source_en,
                    }
                    for it in batch.items
                ],
            }
            _write_json_atomic(in_path, payload)
            exported.append(
                ExportedBatch(
                    batch_id=batch.batch_id,
                    table_name=batch.table_name,
                    in_path=in_path,
                    item_count=len(batch.items),
                    word_count=batch.word_count,
                )
            )
    return exported


def validate_batch_output(
    in_path: Path,
    out_path: Path,
    glossary: Glossary,
) -> BatchValidation:
    inp = json.loads(in_path.read_text(encoding="utf-8"))
    out = json.loads(out_path.read_text(encoding="utf-8"))

    batch_id = str(inp["batch_id"])
    table_name = str(inp["table_name"])
    translations = out.get("translations")
    if not isinstance(translations, dict):
        raise ValueError(f"{out_path}: missing 'translations' object")

    expected = {str(it["key"]): str(it["en"]) for it in inp["items"]}
    got_keys = set(translations.keys())
    exp_keys = set(expected.keys())

    missing = sorted(exp_keys - got_keys)
    extra = sorted(got_keys - exp_keys)

    type_errors: list[LintFinding] = []
    records: list[tuple[str, str, str | None]] = []
    for k, src_en in expected.items():
        if k not in translations:
            records.append((k, src_en, None))
            continue
        raw_val = translations[k]
        if not isinstance(raw_val, str):
            type_errors.append(
                LintFinding(
                    table_name,
                    k,
                    "invalid_value_type",
                    "error",
                    f"expected string, got {type(raw_val).__name__}",
                )
            )
            continue
        records.append((k, src_en, raw_val))

    findings = type_errors + lint_batch_records(table_name, records, glossary)
    errors = [f for f in findings if f.severity == "error"]
    warnings = [f for f in findings if f.severity == "warn"]

    return BatchValidation(
        batch_id=batch_id,
        table_name=table_name,
        missing_keys=missing,
        extra_keys=extra,
        errors=errors,
        warnings=warnings,
    )


def import_batch_file(
    store: TranslationStore,
    in_path: Path,
    out_path: Path,
    glossary: Glossary,
    *,
    status: EntryStatus = "draft",
    translator: str = "subagent",
    propagate_dups: bool = True,
) -> tuple[BatchValidation, ImportReport | None, int]:
    val = validate_batch_output(in_path, out_path, glossary)
    if not val.ok:
        return val, None, 0

    out = json.loads(out_path.read_text(encoding="utf-8"))
    items = [(str(k), v) for k, v in out["translations"].items()]
    report = store.import_translations(val.table_name, items, status=status, translator=translator)
    dups = store.propagate_exact_duplicates(val.table_name, translator=f"{translator}:dedup") if propagate_dups else 0
    return val, report, dups


def audit_store(
    store: TranslationStore,
    tables: list[str],
    glossary: Glossary,
) -> list[LintFinding]:
    findings: list[LintFinding] = []
    for table_name in tables:
        rows = store.fetch_rows(table_name)
        if not rows:
            findings.append(
                LintFinding(
                    table_name,
                    "*",
                    "empty_table",
                    "error",
                    "no rows found in SQLite store (run sync first)",
                )
            )
            continue
        records = [
            (str(r["key"]), str(r["source_en"]), None if r["target_id"] is None else str(r["target_id"]))
            for r in rows
        ]
        findings.extend(lint_batch_records(table_name, records, glossary))
    return findings
