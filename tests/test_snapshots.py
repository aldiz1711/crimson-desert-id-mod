"""Offline integrity checks for versioned Bahasa Indonesia translation snapshots."""

from __future__ import annotations

import gzip
import json
import re
from pathlib import Path

import pytest

from cd_id_mod.linter import load_glossary
from cd_id_mod.selector import load_scope_policies

REPO_ROOT = Path(__file__).resolve().parents[1]
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_VALID_STATUSES = frozenset({"draft", "audited", "locked"})


@pytest.mark.parametrize(
    ("snapshot_rel", "scope_rel", "expected_rows"),
    [
        (
            "translations/full_story_hints_id.jsonl.gz",
            "config/scope_full_story_hints.json",
            73_536,
        ),
        (
            "translations/tier1_id.jsonl.gz",
            "config/scope_tier1.json",
            40_576,
        ),
    ],
)
def test_snapshot_integrity_and_hygiene(
    snapshot_rel: str,
    scope_rel: str,
    expected_rows: int,
) -> None:
    snapshot_path = REPO_ROOT / snapshot_rel
    scope_tables = set(load_scope_policies(REPO_ROOT / scope_rel).keys())
    glossary = load_glossary(REPO_ROOT / "config" / "glossary.toml")

    seen_tables: set[str] = set()
    seen_keys: set[tuple[str, int, str]] = set()
    total = 0

    with gzip.open(snapshot_path, "rt", encoding="utf-8") as fh:
        for line_no, raw in enumerate(fh, start=1):
            if not raw.strip():
                continue
            rec = json.loads(raw)
            table = rec["table"]
            tag = int(rec["tag"])
            key = rec["key"]
            sha = rec["sha"]
            target_id = rec["id"]
            status = rec["status"]

            assert isinstance(table, str) and table in scope_tables, f"{snapshot_rel}:{line_no} unexpected table {table}"
            assert isinstance(key, str) and key, f"{snapshot_rel}:{line_no} empty key"
            assert isinstance(sha, str) and _SHA256_RE.match(sha), f"{snapshot_rel}:{line_no} invalid sha {sha!r}"
            assert isinstance(target_id, str) and target_id.strip(), f"{snapshot_rel}:{line_no} empty id"
            assert status in _VALID_STATUSES, f"{snapshot_rel}:{line_no} invalid status {status!r}"
            assert "source_en" not in rec, f"{snapshot_rel}:{line_no} must not embed vanilla source_en"

            for bad in glossary.forbidden_substrings:
                assert bad not in target_id, f"{snapshot_rel}:{line_no} forbidden token {bad!r}"

            uid = (table, tag, key)
            assert uid not in seen_keys, f"{snapshot_rel}:{line_no} duplicate key {uid}"
            seen_keys.add(uid)
            seen_tables.add(table)
            total += 1

    assert total == expected_rows
    assert seen_tables == scope_tables
