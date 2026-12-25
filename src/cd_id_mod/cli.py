"""CLI entry point for the Crimson Desert Bahasa Indonesia story mod toolchain."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from cd_id_mod import __version__
from cd_id_mod.builder import build_runtime_mod, rebuild_for_game_update
from cd_id_mod.codec import (
    parse_pamt,
    read_game_build_id,
    read_paloc_entry,
    serialize_paloc_container,
)
from cd_id_mod.linter import load_glossary
from cd_id_mod.packager import build_release_packages
from cd_id_mod.pipeline import (
    audit_store,
    export_pending_batches,
    import_batch_file,
    validate_batch_output,
)
from cd_id_mod.runtime_installer import (
    detect_supported_build,
    install_runtime_bundle,
    stage_runtime_bundle,
    uninstall_runtime_bundle,
)
from cd_id_mod.selector import load_scope_policies, should_translate
from cd_id_mod.store import TranslationStore

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GAME_DIR = Path.home() / ".local/share/Steam/steamapps/common/Crimson Desert"
DEFAULT_VENDOR_DIR = REPO_ROOT / "vendor" / "runtime"
DEFAULT_DB = REPO_ROOT / "work" / "translations.db"
DEFAULT_GLOSSARY = REPO_ROOT / "config" / "glossary.toml"
DEFAULT_SCOPE = REPO_ROOT / "config" / "scope_tier1.json"


def _resolve_policies(args: argparse.Namespace) -> dict[str, str]:
    scope_policies = load_scope_policies(Path(args.scope)) if getattr(args, "scope", None) else {}
    if getattr(args, "tables", None):
        requested = [t.strip() for t in args.tables.split(",") if t.strip()]
        return {t: scope_policies.get(t, "all") for t in requested}
    return scope_policies


def _resolve_tables(args: argparse.Namespace) -> list[str]:
    return list(_resolve_policies(args).keys())


def cmd_inspect(args: argparse.Namespace) -> int:
    game_dir = Path(args.game_dir)
    build = read_game_build_id(game_dir)
    supported = detect_supported_build(build) or "UNSUPPORTED"
    print(
        f"Build: {supported} | exe_size={build.exe_size} "
        f"pe_timestamp=0x{build.pe_timestamp:08X} size_of_image=0x{build.size_of_image:X}"
    )
    entries = parse_pamt(game_dir / "0020" / "0.pamt", full_paths=True)
    total = 0
    for entry in sorted(entries, key=lambda e: e.basename):
        container = read_paloc_entry(entry)
        tags = sorted({r.tag for r in container.entries})
        total += len(container.entries)
        print(f"  {entry.basename:30s} | tag={tags!s:6s} | rows={len(container.entries):6d} | {entry.path}")
    print(f"Total: {len(entries)} tables, {total} rows")
    return 0


def cmd_smoke_stage(args: argparse.Namespace) -> int:
    game_dir = Path(args.game_dir)
    out_dir = Path(args.out_dir)
    entries = {e.basename: e for e in parse_pamt(game_dir / "0020" / "0.pamt", full_paths=True)}
    target = entries["sequencer.paloc"]
    container = read_paloc_entry(target)
    edited = 0
    for rec in container.entries:
        if rec.key == "meetalustain_0030_dlc_player_00104":
            rec.value = "Dan soal para Greymanes... jangan coret kami dulu."
            edited += 1
        elif rec.key == "darkmoon_mount_4000_npc_00_00010":
            rec.value = "Mereka pergi menjalankan suatu misi, tetapi aku belum mendengar kabar darinya sejak saat itu."
            edited += 1
    if edited == 0:
        raise RuntimeError("Smoke keys not found in sequencer.paloc")
    new_bytes = serialize_paloc_container(container)
    staged = stage_runtime_bundle(game_dir, {target.path: new_bytes}, out_dir)
    for item in staged:
        print(f"Staged {item.game_path} ({item.size} bytes, sha256={item.sha256[:12]}...)")
    return 0


def cmd_sync(args: argparse.Namespace) -> int:
    policies = _resolve_policies(args)
    with TranslationStore(Path(args.db)) as store:
        rep = store.sync_from_game(Path(args.game_dir), tables=list(policies.keys()), policies=policies)
    print(
        f"Synced {rep.tables_synced} tables: inserted={rep.inserted}, "
        f"unchanged={rep.unchanged}, source_changed={rep.source_changed}, deleted={rep.deleted}"
    )
    return 0


def cmd_preview_filter(args: argparse.Namespace) -> int:
    policies = _resolve_policies(args)
    game_dir = Path(args.game_dir)
    pamt_by_name = {e.basename: e for e in parse_pamt(game_dir / "0020" / "0.pamt", full_paths=True)}
    tot_in = tot_skip = tot_uniq = 0
    for table_name, policy in policies.items():
        if table_name not in pamt_by_name:
            raise ValueError(f"Unknown table: {table_name}")
        c = read_paloc_entry(pamt_by_name[table_name])
        inc = [r.value for r in c.entries if should_translate(policy, r.value)]
        exc = [r.value for r in c.entries if not should_translate(policy, r.value)]
        uniq_inc = len(set(inc))
        tot_in += len(inc)
        tot_skip += len(exc)
        tot_uniq += uniq_inc
        print(
            f"  {table_name:26s} | policy={policy:26s} | "
            f"include={len(inc):6d} (uniq={uniq_inc:5d}) | skip_ui={len(exc):6d}"
        )
        if args.samples > 0:
            for s in inc[: args.samples]:
                print(f"    [+] {s.replace(chr(10), ' ')[:95]}")
            for s in exc[: args.samples]:
                print(f"    [-] {s.replace(chr(10), ' ')[:95]}")
    print(f"TOTAL: include={tot_in} (uniq={tot_uniq}), skip_ui={tot_skip}")
    return 0


def cmd_dedup_cross_table(args: argparse.Namespace) -> int:
    tables = _resolve_tables(args)
    with TranslationStore(Path(args.db)) as store:
        n = store.propagate_cross_table_duplicates(tables, translator=args.translator)
    print(f"Cross-table dedup applied to {n} row(s) across {len(tables)} table(s)")
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    tables = _resolve_tables(args)
    with TranslationStore(Path(args.db)) as store:
        st = store.stats(tables=tables)
    tot_scope = tot_done = tot_skip = 0
    for t in tables:
        c = st.get(t, {"untranslated": 0, "draft": 0, "audited": 0, "locked": 0, "skipped_ui": 0})
        skip = c.get("skipped_ui", 0)
        done = c["draft"] + c["audited"] + c["locked"]
        scope = done + c["untranslated"]
        tot_scope += scope
        tot_done += done
        tot_skip += skip
        pct = (done / scope * 100.0) if scope else 100.0
        print(
            f"  {t:26s} | {done:6d}/{scope:6d} ({pct:5.1f}%) | "
            f"untrans={c['untranslated']:5d} draft={c['draft']:5d} audited={c['audited']:5d} "
            f"locked={c['locked']:5d} skip_ui={skip:5d}"
        )
    tot_pct = (tot_done / tot_scope * 100.0) if tot_scope else 100.0
    print(f"TOTAL: {tot_done}/{tot_scope} ({tot_pct:.1f}%) | skipped_ui={tot_skip}")
    return 0


def cmd_export_batches(args: argparse.Namespace) -> int:
    tables = _resolve_tables(args)
    with TranslationStore(Path(args.db)) as store:
        exported = export_pending_batches(
            store,
            tables,
            Path(args.out_dir),
            max_items=args.max_items,
            max_words=args.max_words,
        )
    print(f"Exported {len(exported)} batch(es) into {args.out_dir}")
    for b in exported[:10]:
        print(f"  {b.batch_id}: {b.item_count} items, ~{b.word_count} words -> {b.in_path.name}")
    if len(exported) > 10:
        print(f"  ... ({len(exported) - 10} more)")
    return 0


def cmd_validate_batch(args: argparse.Namespace) -> int:
    glossary = load_glossary(Path(args.glossary))
    val = validate_batch_output(Path(args.in_file), Path(args.out_file), glossary)
    limit = int(getattr(args, "max_errors", 10))
    print(
        f"{val.batch_id}: ok={val.ok} missing={len(val.missing_keys)} "
        f"extra={len(val.extra_keys)} errors={len(val.errors)} warnings={len(val.warnings)}"
    )
    for k in val.missing_keys[:limit]:
        print(f"  MISSING: {k}")
    for k in val.extra_keys[:limit]:
        print(f"  EXTRA: {k}")
    for e in val.errors[:limit]:
        print(f"  ERROR [{e.rule}] {e.key}: {e.detail}")
    for w in val.warnings[:5]:
        print(f"  WARN  [{w.rule}] {w.key}: {w.detail}")
    return 0 if val.ok else 1


def cmd_import_batch(args: argparse.Namespace) -> int:
    glossary = load_glossary(Path(args.glossary))
    with TranslationStore(Path(args.db)) as store:
        val, rep, dups = import_batch_file(
            store,
            Path(args.in_file),
            Path(args.out_file),
            glossary,
            status=args.status,
            translator=args.translator,
        )
    if not val.ok or rep is None or rep.rejected:
        rej_count = len(rep.rejected) if rep is not None else 0
        print(
            f"REJECTED {val.batch_id}: missing={len(val.missing_keys)} "
            f"extra={len(val.extra_keys)} errors={len(val.errors)} store_rejected={rej_count}"
        )
        for e in val.errors[:10]:
            print(f"  ERROR [{e.rule}] {e.key}: {e.detail}")
        if rep is not None:
            for k, why in rep.rejected[:10]:
                print(f"  STORE_REJECTED {k}: {why}")
        return 1
    print(
        f"IMPORTED {val.batch_id}: applied={rep.applied}, skipped_locked={rep.skipped_locked}, "
        f"dups_propagated={dups}, warnings={len(val.warnings)}"
    )
    return 0


def cmd_import_dir(args: argparse.Namespace) -> int:
    glossary = load_glossary(Path(args.glossary))
    batch_dir = Path(args.dir)
    pattern = f"{args.prefix}_*.out.json" if args.prefix else "*.out.json"
    out_files = sorted(batch_dir.glob(pattern))
    ok_files = failed_files = total_applied = total_dups = 0
    with TranslationStore(Path(args.db)) as store:
        for out_path in out_files:
            in_path = out_path.with_name(out_path.name.replace(".out.json", ".in.json"))
            if not in_path.is_file():
                continue
            try:
                val, rep, dups = import_batch_file(
                    store,
                    in_path,
                    out_path,
                    glossary,
                    status=args.status,
                    translator=args.translator,
                )
            except (json.JSONDecodeError, ValueError, KeyError) as exc:
                failed_files += 1
                print(f"  MALFORMED {out_path.name}: {exc}")
                continue
            if val.ok and rep is not None and not rep.rejected:
                ok_files += 1
                total_applied += rep.applied
                total_dups += dups
            else:
                failed_files += 1
                rej_count = len(rep.rejected) if rep is not None else 0
                print(
                    f"  REJECTED {val.batch_id}: missing={len(val.missing_keys)} "
                    f"extra={len(val.extra_keys)} errors={len(val.errors)} store_rejected={rej_count}"
                )
    print(
        f"Imported {ok_files} batch(es) ({failed_files} rejected): "
        f"applied={total_applied}, dups_propagated={total_dups}"
    )
    return 0 if failed_files == 0 else 1


def cmd_audit(args: argparse.Namespace) -> int:
    tables = _resolve_tables(args)
    glossary = load_glossary(Path(args.glossary))
    with TranslationStore(Path(args.db)) as store:
        findings = audit_store(store, tables, glossary)
    errors = [f for f in findings if f.severity == "error"]
    warns = [f for f in findings if f.severity == "warn"]
    print(f"Audit across {len(tables)} tables: errors={len(errors)}, warnings={len(warns)}")
    for e in errors[:15]:
        print(f"  ERROR [{e.table_name}:{e.rule}] {e.key}: {e.detail}")
    for w in warns[:15]:
        print(f"  WARN  [{w.table_name}:{w.rule}] {w.key}: {w.detail}")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps([f.__dict__ for f in findings], ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
    return 0 if not errors else 1


def cmd_build(args: argparse.Namespace) -> int:
    tables = _resolve_tables(args)
    glossary = load_glossary(Path(args.glossary))
    with TranslationStore(Path(args.db)) as store:
        res = build_runtime_mod(
            store,
            Path(args.game_dir),
            tables,
            glossary,
            Path(args.out_dir),
            allow_partial=args.allow_partial,
        )
    print(
        f"Built {res.build_name} bundle: {len(res.staged_tables)} tables, "
        f"{res.translated_rows}/{res.total_scope_rows} rows, warnings={res.warning_count}"
    )
    print(f"Report: {res.report_path}")
    return 0


def cmd_rebuild(args: argparse.Namespace) -> int:
    policies = _resolve_policies(args)
    tables = list(policies.keys())
    glossary = load_glossary(Path(args.glossary))
    with TranslationStore(Path(args.db)) as store:
        res = rebuild_for_game_update(
            store,
            Path(args.game_dir),
            tables,
            glossary,
            Path(args.batches_dir),
            Path(args.out_dir),
            policies=policies,
        )
    sr = res.sync_report
    print(
        f"Sync: inserted={sr.inserted}, unchanged={sr.unchanged}, "
        f"source_changed={sr.source_changed}, deleted={sr.deleted}"
    )
    if res.pending_batches:
        print(f"Delta remaining: {len(res.pending_batches)} batch(es) exported to {args.batches_dir}")
        return 2
    assert res.build_result is not None
    print(f"Rebuilt clean bundle at {args.out_dir} ({res.build_result.translated_rows} rows)")
    return 0


def cmd_export_snapshot(args: argparse.Namespace) -> int:
    tables = _resolve_tables(args)
    with TranslationStore(Path(args.db)) as store:
        count = store.export_jsonl_gz(Path(args.out), tables=tables)
    print(f"Exported {count} translated rows to {args.out}")
    return 0


def cmd_load_snapshot(args: argparse.Namespace) -> int:
    with TranslationStore(Path(args.db)) as store:
        applied, skipped = store.load_jsonl_gz(Path(args.in_file))
    print(f"Loaded snapshot {args.in_file}: applied={applied}, skipped={skipped}")
    return 0


def cmd_install_runtime(args: argparse.Namespace) -> int:
    actions = install_runtime_bundle(
        Path(args.game_dir),
        Path(args.stage_dir),
        Path(args.vendor_dir),
    )
    for k, v in actions.items():
        print(f"{k}: {v}")
    print('Steam Launch Options required on Linux/Proton: WINEDLLOVERRIDES="winmm=n,b" %command%')
    return 0


def cmd_uninstall_runtime(args: argparse.Namespace) -> int:
    actions = uninstall_runtime_bundle(Path(args.game_dir), remove_loader=args.remove_loader)
    for k, v in actions.items():
        print(f"{k}: {v}")
    return 0


def cmd_package(args: argparse.Namespace) -> int:
    tier1_dir = Path(args.tier1_stage) if args.tier1_stage else None
    out_dir = Path(args.out_dir) if args.out_dir else Path(f"dist/releases/v{args.version}")
    res = build_release_packages(
        version=args.version,
        full_stage_dir=Path(args.full_stage),
        tier1_stage_dir=tier1_dir,
        out_dir=out_dir,
        license_path=Path(args.license_file),
        game_build=args.game_build,
        steam_build_id=args.steam_build_id,
    )
    for item in res.archives:
        print(
            f"PACKAGED [{item.variant}] {item.zip_path.name} "
            f"({item.size_bytes:,} bytes, {item.table_count} tables, sha256={item.sha256[:12]}...)"
        )
    print(f"Checksums: {res.checksums_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="cd-id-mod")
    sub = p.add_subparsers(dest="command", required=True)

    p_ins = sub.add_parser("inspect", help="Inspect installed Crimson Desert 0020 PALOC tables")
    p_ins.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_ins.set_defaults(func=cmd_inspect)

    p_smk = sub.add_parser("smoke-stage", help="Build minimal PR-0 smoke runtime bundle")
    p_smk.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_smk.add_argument("--out-dir", default="dist/smoke-pr0")
    p_smk.set_defaults(func=cmd_smoke_stage)

    p_sync = sub.add_parser("sync", help="Idempotently extract stock English tables into SQLite")
    p_sync.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_sync.add_argument("--db", default=str(DEFAULT_DB))
    p_sync.add_argument("--scope", default=str(DEFAULT_SCOPE))
    p_sync.add_argument("--tables", default="")
    p_sync.set_defaults(func=cmd_sync)

    p_pf = sub.add_parser("preview-filter", help="Preview selective row filtering on mixed tables")
    p_pf.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_pf.add_argument("--scope", required=True)
    p_pf.add_argument("--tables", default="")
    p_pf.add_argument("--samples", type=int, default=2)
    p_pf.set_defaults(func=cmd_preview_filter)

    p_dd = sub.add_parser("dedup-cross-table", help="Reuse identical translated strings across tables")
    p_dd.add_argument("--db", default=str(DEFAULT_DB))
    p_dd.add_argument("--scope", default=str(DEFAULT_SCOPE))
    p_dd.add_argument("--tables", default="")
    p_dd.add_argument("--translator", default="cross-dedup")
    p_dd.set_defaults(func=cmd_dedup_cross_table)

    p_st = sub.add_parser("status", help="Show translation coverage per table")
    p_st.add_argument("--db", default=str(DEFAULT_DB))
    p_st.add_argument("--scope", default=str(DEFAULT_SCOPE))
    p_st.add_argument("--tables", default="")
    p_st.set_defaults(func=cmd_status)

    p_exp = sub.add_parser("export-batches", help="Export untranslated scene batches for subagents")
    p_exp.add_argument("--db", default=str(DEFAULT_DB))
    p_exp.add_argument("--scope", default=str(DEFAULT_SCOPE))
    p_exp.add_argument("--tables", default="")
    p_exp.add_argument("--out-dir", default="work/batches")
    p_exp.add_argument("--max-items", type=int, default=200)
    p_exp.add_argument("--max-words", type=int, default=2400)
    p_exp.set_defaults(func=cmd_export_batches)

    p_val = sub.add_parser("validate-batch", help="Validate a translated batch JSON file")
    p_val.add_argument("--in-file", required=True)
    p_val.add_argument("--out-file", required=True)
    p_val.add_argument("--glossary", default=str(DEFAULT_GLOSSARY))
    p_val.add_argument("--max-errors", type=int, default=10)
    p_val.set_defaults(func=cmd_validate_batch)

    p_imp = sub.add_parser("import-batch", help="Validate and import a translated batch into SQLite")
    p_imp.add_argument("--db", default=str(DEFAULT_DB))
    p_imp.add_argument("--in-file", required=True)
    p_imp.add_argument("--out-file", required=True)
    p_imp.add_argument("--glossary", default=str(DEFAULT_GLOSSARY))
    p_imp.add_argument("--status", default="draft")
    p_imp.add_argument("--translator", default="subagent")
    p_imp.set_defaults(func=cmd_import_batch)

    p_impd = sub.add_parser("import-dir", help="Validate and import all *.out.json batches from a directory")
    p_impd.add_argument("--db", default=str(DEFAULT_DB))
    p_impd.add_argument("--dir", default="work/batches")
    p_impd.add_argument("--prefix", default="")
    p_impd.add_argument("--glossary", default=str(DEFAULT_GLOSSARY))
    p_impd.add_argument("--status", default="draft")
    p_impd.add_argument("--translator", default="subagent")
    p_impd.set_defaults(func=cmd_import_dir)

    p_aud = sub.add_parser("audit", help="Run deterministic quality audit across store tables")
    p_aud.add_argument("--db", default=str(DEFAULT_DB))
    p_aud.add_argument("--scope", default=str(DEFAULT_SCOPE))
    p_aud.add_argument("--tables", default="")
    p_aud.add_argument("--glossary", default=str(DEFAULT_GLOSSARY))
    p_aud.add_argument("--json-out", default="")
    p_aud.set_defaults(func=cmd_audit)

    p_bld = sub.add_parser("build", help="Build and round-trip verify runtime mod bundle")
    p_bld.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_bld.add_argument("--db", default=str(DEFAULT_DB))
    p_bld.add_argument("--scope", default=str(DEFAULT_SCOPE))
    p_bld.add_argument("--tables", default="")
    p_bld.add_argument("--glossary", default=str(DEFAULT_GLOSSARY))
    p_bld.add_argument("--out-dir", default="dist/build-27471360-tier1")
    p_bld.add_argument("--allow-partial", action="store_true")
    p_bld.set_defaults(func=cmd_build)

    p_reb = sub.add_parser("rebuild", help="Sync against updated Steam build and rebuild or emit deltas")
    p_reb.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_reb.add_argument("--db", default=str(DEFAULT_DB))
    p_reb.add_argument("--scope", default=str(DEFAULT_SCOPE))
    p_reb.add_argument("--tables", default="")
    p_reb.add_argument("--glossary", default=str(DEFAULT_GLOSSARY))
    p_reb.add_argument("--batches-dir", default="work/delta-batches")
    p_reb.add_argument("--out-dir", default="dist/build-27471360-tier1")
    p_reb.set_defaults(func=cmd_rebuild)

    p_exps = sub.add_parser("export-snapshot", help="Export SQLite translations to portable gzipped JSONL")
    p_exps.add_argument("--db", default=str(DEFAULT_DB))
    p_exps.add_argument("--scope", default=str(DEFAULT_SCOPE))
    p_exps.add_argument("--tables", default="")
    p_exps.add_argument("--out", default="translations/tier1_id.jsonl.gz")
    p_exps.set_defaults(func=cmd_export_snapshot)

    p_lds = sub.add_parser("load-snapshot", help="Load portable gzipped JSONL translations into SQLite")
    p_lds.add_argument("--db", default=str(DEFAULT_DB))
    p_lds.add_argument("--in-file", required=True)
    p_lds.set_defaults(func=cmd_load_snapshot)

    p_inst = sub.add_parser("install-runtime", help="Install staged bundle via CdummRuntime.asi")
    p_inst.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_inst.add_argument("--stage-dir", required=True)
    p_inst.add_argument("--vendor-dir", default=str(DEFAULT_VENDOR_DIR))
    p_inst.set_defaults(func=cmd_install_runtime)

    p_uninst = sub.add_parser("uninstall-runtime", help="Remove runtime manifest and staged files")
    p_uninst.add_argument("--game-dir", default=str(DEFAULT_GAME_DIR))
    p_uninst.add_argument("--remove-loader", action="store_true")
    p_uninst.set_defaults(func=cmd_uninstall_runtime)

    p_pkg = sub.add_parser("package", help="Build deterministic release ZIPs for NexusMods and GitHub Releases")
    p_pkg.add_argument("--version", default=__version__)
    p_pkg.add_argument("--full-stage", required=True)
    p_pkg.add_argument("--tier1-stage", default="")
    p_pkg.add_argument("--out-dir", default="")
    p_pkg.add_argument("--license-file", default=str(REPO_ROOT / "LICENSE"))
    p_pkg.add_argument("--game-build", default="2.07.03")
    p_pkg.add_argument("--steam-build-id", default="27471360")
    p_pkg.set_defaults(func=cmd_package)

    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
