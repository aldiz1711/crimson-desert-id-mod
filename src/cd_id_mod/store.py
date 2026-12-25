"""Idempotent SQLite translation memory keyed by (table_name, tag, key)."""

from __future__ import annotations

import hashlib
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from cd_id_mod.codec import parse_pamt, read_game_build_id, read_paloc_entry
from cd_id_mod.selector import should_translate
from cd_id_mod.tokens import validate_tokens

EntryStatus = Literal["untranslated", "draft", "audited", "locked", "skipped_ui"]
VALID_STATUSES: frozenset[str] = frozenset({"untranslated", "draft", "audited", "locked", "skipped_ui"})

ENTRIES_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS entries (
    table_name TEXT NOT NULL,
    tag INTEGER NOT NULL,
    key TEXT NOT NULL,
    row_order INTEGER NOT NULL,
    source_en TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    target_id TEXT,
    status TEXT NOT NULL CHECK(status IN ('untranslated', 'draft', 'audited', 'locked', 'skipped_ui')),
    translator TEXT,
    notes TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (table_name, tag, key)
)
"""

INDEX_SQLS = (
    "CREATE INDEX IF NOT EXISTS idx_entries_table_status ON entries(table_name, status)",
    "CREATE INDEX IF NOT EXISTS idx_entries_table_order ON entries(table_name, row_order)",
    "CREATE INDEX IF NOT EXISTS idx_entries_source_sha ON entries(source_sha256)",
)

SCHEMA_SQL = (
    "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);\n"
    + ENTRIES_TABLE_SQL
    + ";\n"
    + ";\n".join(INDEX_SQLS)
    + ";\n"
)


@dataclass(frozen=True)
class SyncReport:
    tables_synced: int
    inserted: int
    unchanged: int
    source_changed: int
    deleted: int


@dataclass(frozen=True)
class ImportReport:
    applied: int
    skipped_locked: int
    rejected: list[tuple[str, str]]


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TranslationStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA journal_mode=WAL;")
        self.conn.execute("PRAGMA synchronous=NORMAL;")
        self.conn.executescript(SCHEMA_SQL)
        self._migrate_entries_check_if_needed()
        self.conn.commit()

    def _migrate_entries_check_if_needed(self) -> None:
        row = self.conn.execute(
            "SELECT sql FROM sqlite_master WHERE type='table' AND name='entries'"
        ).fetchone()
        if row is None or "'skipped_ui'" in str(row["sql"]):
            return
        with self.conn:
            self.conn.execute("ALTER TABLE entries RENAME TO entries_old")
            self.conn.execute(ENTRIES_TABLE_SQL)
            self.conn.execute(
                "INSERT INTO entries(table_name, tag, key, row_order, source_en, source_sha256, "
                "target_id, status, translator, notes, updated_at) "
                "SELECT table_name, tag, key, row_order, source_en, source_sha256, "
                "target_id, status, translator, notes, updated_at FROM entries_old"
            )
            self.conn.execute("DROP TABLE entries_old")
            for idx_sql in INDEX_SQLS:
                self.conn.execute(idx_sql)

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "TranslationStore":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def set_meta(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO meta(key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    def get_meta(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        return str(row["value"]) if row else None

    def sync_table_rows(
        self,
        table_name: str,
        rows: list[tuple[int, str, str]],
        *,
        policy: str = "all",
    ) -> SyncReport:
        """Idempotently align a table's stock rows against SQLite under a row policy."""
        now = _utc_now()
        existing = {
            (int(r["tag"]), str(r["key"])): (str(r["source_sha256"]), r["target_id"], str(r["status"]))
            for r in self.conn.execute(
                "SELECT tag, key, source_sha256, target_id, status FROM entries WHERE table_name = ?",
                (table_name,),
            )
        }
        seen: set[tuple[int, str]] = set()
        inserted = unchanged = source_changed = 0

        with self.conn:
            for row_order, (tag, key, source_en) in enumerate(rows):
                pk = (tag, key)
                seen.add(pk)
                sha = _sha256_text(source_en)
                want_trans = should_translate(policy, source_en)
                default_status = "untranslated" if want_trans else "skipped_ui"
                prev = existing.get(pk)
                if prev is None:
                    self.conn.execute(
                        "INSERT INTO entries(table_name, tag, key, row_order, source_en, source_sha256, "
                        "target_id, status, translator, notes, updated_at) "
                        "VALUES (?, ?, ?, ?, ?, ?, NULL, ?, NULL, NULL, ?)",
                        (table_name, tag, key, row_order, source_en, sha, default_status, now),
                    )
                    inserted += 1
                else:
                    prev_sha, prev_target, prev_status = prev
                    if prev_sha == sha:
                        # Handle policy transitions safely without discarding translated rows
                        if prev_status == "skipped_ui" and want_trans:
                            new_status = "draft" if prev_target is not None else "untranslated"
                            self.conn.execute(
                                "UPDATE entries SET row_order = ?, status = ?, updated_at = ? "
                                "WHERE table_name = ? AND tag = ? AND key = ?",
                                (row_order, new_status, now, table_name, tag, key),
                            )
                        elif prev_status not in ("skipped_ui", "locked") and not want_trans:
                            self.conn.execute(
                                "UPDATE entries SET row_order = ?, status = 'skipped_ui', updated_at = ? "
                                "WHERE table_name = ? AND tag = ? AND key = ?",
                                (row_order, now, table_name, tag, key),
                            )
                        else:
                            self.conn.execute(
                                "UPDATE entries SET row_order = ? WHERE table_name = ? AND tag = ? AND key = ?",
                                (row_order, table_name, tag, key),
                            )
                        unchanged += 1
                    else:
                        note = f"previous_target={prev_target}" if prev_target else None
                        self.conn.execute(
                            "UPDATE entries SET row_order = ?, source_en = ?, source_sha256 = ?, "
                            "target_id = NULL, status = ?, notes = ?, updated_at = ? "
                            "WHERE table_name = ? AND tag = ? AND key = ?",
                            (row_order, source_en, sha, default_status, note, now, table_name, tag, key),
                        )
                        source_changed += 1

            obsolete = set(existing) - seen
            for tag, key in obsolete:
                self.conn.execute(
                    "DELETE FROM entries WHERE table_name = ? AND tag = ? AND key = ?",
                    (table_name, tag, key),
                )

        return SyncReport(
            tables_synced=1,
            inserted=inserted,
            unchanged=unchanged,
            source_changed=source_changed,
            deleted=len(obsolete),
        )

    def sync_from_game(
        self,
        game_dir: Path,
        tables: list[str] | None = None,
        *,
        policies: dict[str, str] | None = None,
    ) -> SyncReport:
        build = read_game_build_id(game_dir)
        self.set_meta("exe_size", str(build.exe_size))
        self.set_meta("pe_timestamp", f"0x{build.pe_timestamp:08X}")
        self.set_meta("paver_hex", build.paver_hex)

        if policies is not None and tables is None:
            tables = list(policies.keys())
        wanted = set(tables) if tables is not None else None
        pamt_entries = parse_pamt(game_dir / "0020" / "0.pamt", full_paths=True)
        available = {e.basename for e in pamt_entries}
        if wanted is not None:
            unknown = sorted(wanted - available)
            if unknown:
                raise ValueError(f"Unknown table(s) not present in 0020/0.pamt: {', '.join(unknown)}")
        tot_t = tot_ins = tot_unc = tot_chg = tot_del = 0
        for pe in sorted(pamt_entries, key=lambda e: e.basename):
            if wanted is not None and pe.basename not in wanted:
                continue
            container = read_paloc_entry(pe)
            rows = [(r.tag, r.key, r.value) for r in container.entries]
            policy = policies.get(pe.basename, "all") if policies else "all"
            rep = self.sync_table_rows(pe.basename, rows, policy=policy)
            tot_t += rep.tables_synced
            tot_ins += rep.inserted
            tot_unc += rep.unchanged
            tot_chg += rep.source_changed
            tot_del += rep.deleted
        return SyncReport(tot_t, tot_ins, tot_unc, tot_chg, tot_del)

    def fetch_rows(
        self,
        table_name: str,
        *,
        statuses: tuple[EntryStatus, ...] | None = None,
    ) -> list[sqlite3.Row]:
        if statuses:
            placeholders = ",".join("?" for _ in statuses)
            sql = (
                f"SELECT table_name, tag, key, row_order, source_en, source_sha256, target_id, status "
                f"FROM entries WHERE table_name = ? AND status IN ({placeholders}) ORDER BY row_order"
            )
            return list(self.conn.execute(sql, (table_name, *statuses)))
        sql = (
            "SELECT table_name, tag, key, row_order, source_en, source_sha256, target_id, status "
            "FROM entries WHERE table_name = ? ORDER BY row_order"
        )
        return list(self.conn.execute(sql, (table_name,)))

    def import_translations(
        self,
        table_name: str,
        items: list[tuple[str, str]],  # (key, target_id)
        *,
        status: EntryStatus = "draft",
        translator: str = "subagent",
        force_locked: bool = False,
    ) -> ImportReport:
        if status not in VALID_STATUSES:
            raise ValueError(f"Invalid status: {status}")

        existing = {
            str(r["key"]): (int(r["tag"]), str(r["source_en"]), str(r["status"]))
            for r in self.conn.execute(
                "SELECT tag, key, source_en, status FROM entries WHERE table_name = ?",
                (table_name,),
            )
        }
        now = _utc_now()
        applied = skipped_locked = 0
        rejected: list[tuple[str, str]] = []

        with self.conn:
            for key, target_id in items:
                meta = existing.get(key)
                if meta is None:
                    rejected.append((key, "key not found in store"))
                    continue
                tag, source_en, cur_status = meta
                if cur_status == "locked" and not force_locked:
                    skipped_locked += 1
                    continue
                tok_errs = validate_tokens(source_en, target_id)
                if tok_errs:
                    rejected.append((key, "; ".join(tok_errs)))
                    continue
                self.conn.execute(
                    "UPDATE entries SET target_id = ?, status = ?, translator = ?, updated_at = ? "
                    "WHERE table_name = ? AND tag = ? AND key = ?",
                    (target_id, status, translator, now, table_name, tag, key),
                )
                applied += 1

        return ImportReport(applied=applied, skipped_locked=skipped_locked, rejected=rejected)

    def propagate_exact_duplicates(self, table_name: str, *, translator: str = "dedup") -> int:
        """Copy audited/draft translations to untranslated rows with identical source_sha256 in the same table."""
        now = _utc_now()
        with self.conn:
            cur = self.conn.execute(
                """
                UPDATE entries
                SET target_id = (
                    SELECT src.target_id FROM entries AS src
                    WHERE src.table_name = entries.table_name
                      AND src.source_sha256 = entries.source_sha256
                      AND src.target_id IS NOT NULL
                      AND src.status IN ('locked', 'audited', 'draft')
                    ORDER BY CASE src.status WHEN 'locked' THEN 1 WHEN 'audited' THEN 2 ELSE 3 END
                    LIMIT 1
                ),
                status = 'draft',
                translator = ?,
                updated_at = ?
                WHERE table_name = ?
                  AND status = 'untranslated'
                  AND EXISTS (
                    SELECT 1 FROM entries AS src
                    WHERE src.table_name = entries.table_name
                      AND src.source_sha256 = entries.source_sha256
                      AND src.target_id IS NOT NULL
                      AND src.status IN ('locked', 'audited', 'draft')
                  )
                """,
                (translator, now, table_name),
            )
            return cur.rowcount

    def propagate_cross_table_duplicates(
        self,
        target_tables: list[str],
        *,
        translator: str = "cross-dedup",
    ) -> int:
        """Reuse verified translations for identical source_sha256 strings across tables."""
        now = _utc_now()
        total = 0
        with self.conn:
            for table_name in target_tables:
                cur = self.conn.execute(
                    """
                    UPDATE entries
                    SET target_id = (
                        SELECT src.target_id FROM entries AS src
                        WHERE src.source_sha256 = entries.source_sha256
                          AND src.target_id IS NOT NULL
                          AND src.status IN ('locked', 'audited', 'draft')
                        ORDER BY CASE src.status WHEN 'locked' THEN 1 WHEN 'audited' THEN 2 ELSE 3 END
                        LIMIT 1
                    ),
                    status = 'draft',
                    translator = ?,
                    updated_at = ?
                    WHERE table_name = ?
                      AND status = 'untranslated'
                      AND EXISTS (
                        SELECT 1 FROM entries AS src
                        WHERE src.source_sha256 = entries.source_sha256
                          AND src.target_id IS NOT NULL
                          AND src.status IN ('locked', 'audited', 'draft')
                      )
                    """,
                    (translator, now, table_name),
                )
                total += cur.rowcount
        return total

    def export_jsonl_gz(self, out_path: Path, tables: list[str] | None = None) -> int:
        """Export translated rows to a deterministic gzipped JSONL backup."""
        import gzip
        import io
        import json

        out_path.parent.mkdir(parents=True, exist_ok=True)
        sql = (
            "SELECT table_name, tag, key, source_sha256, target_id, status, translator "
            "FROM entries WHERE target_id IS NOT NULL AND status NOT IN ('untranslated', 'skipped_ui') "
            "ORDER BY table_name, tag, key"
        )
        wanted = set(tables) if tables is not None else None
        count = 0
        tmp = out_path.with_name(out_path.name + ".tmp")
        with gzip.GzipFile(tmp, "wb", mtime=0) as gz, io.TextIOWrapper(gz, encoding="utf-8") as fh:
            for row in self.conn.execute(sql):
                if wanted is not None and str(row["table_name"]) not in wanted:
                    continue
                rec = {
                    "table": str(row["table_name"]),
                    "tag": int(row["tag"]),
                    "key": str(row["key"]),
                    "sha": str(row["source_sha256"]),
                    "id": str(row["target_id"]),
                    "status": str(row["status"]),
                    "translator": row["translator"],
                }
                fh.write(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n")
                count += 1
        tmp.replace(out_path)
        return count

    def load_jsonl_gz(self, in_path: Path) -> tuple[int, int]:
        """Restore translations from a gzipped JSONL snapshot when source_sha256 matches."""
        import gzip
        import json

        applied = skipped = 0
        now = _utc_now()
        with gzip.open(in_path, "rt", encoding="utf-8") as fh, self.conn:
            for line in fh:
                line = line.strip()
                if not line:
                    continue
                rec = json.loads(line)
                cur = self.conn.execute(
                    "UPDATE entries SET target_id = ?, status = ?, translator = ?, updated_at = ? "
                    "WHERE table_name = ? AND tag = ? AND key = ? AND source_sha256 = ? "
                    "AND status NOT IN ('locked', 'skipped_ui')",
                    (
                        rec["id"],
                        rec.get("status", "draft"),
                        rec.get("translator", "snapshot"),
                        now,
                        rec["table"],
                        int(rec["tag"]),
                        rec["key"],
                        rec["sha"],
                    ),
                )
                if cur.rowcount:
                    applied += 1
                else:
                    skipped += 1
        return applied, skipped

    def stats(self, tables: list[str] | None = None) -> dict[str, dict[str, int]]:
        out: dict[str, dict[str, int]] = {}
        sql = "SELECT table_name, status, COUNT(*) AS cnt FROM entries GROUP BY table_name, status"
        for row in self.conn.execute(sql):
            t = str(row["table_name"])
            if tables is not None and t not in tables:
                continue
            out.setdefault(t, {"untranslated": 0, "draft": 0, "audited": 0, "locked": 0, "skipped_ui": 0})
            out[t][str(row["status"])] = int(row["cnt"])
        return out
