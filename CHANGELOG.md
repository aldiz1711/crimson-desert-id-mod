# Changelog

All notable changes to this project are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.0] - 2026-12-26

### Added
- Full 16-table Bahasa Indonesia localization snapshot (`translations/full_story_hints_id.jsonl.gz`, 73,536 translated rows) for Crimson Desert `2.07.03` (Steam build `27471360`).
- Lightweight 5-table Story-Only snapshot (`translations/tier1_id.jsonl.gz`, 40,576 translated rows).
- Deterministic mixed-table row selector (`src/cd_id_mod/selector.py`) that marks 39,298 pure UI, item, and skill labels as `skipped_ui` so they remain stock English.
- Binary PAMT, PAZ, and PALOC codec (`src/cd_id_mod/codec.py`) with byte-exact round-trip verification before staging.
- Runtime staging, install, and rollback workflow (`src/cd_id_mod/runtime_installer.py`) targeting `CdummRuntime.asi` without modifying vanilla `.paz`, `.pamt`, or `meta/` files.
- Deterministic release packager (`cd-id-mod package`) producing CDUMM VFS and manual runtime ZIP archives with SHA-256 manifests and zero bundled `.dll` or `.asi` binaries.
- Offline snapshot integrity tests (`tests/test_snapshots.py`), GitHub Actions CI (Python 3.11 and 3.13), bilingual documentation (`README.md`, `README.id.md`, `docs/`), and GitHub issue forms.

[1.0.0]: https://github.com/aldiz1711/crimson-desert-id-mod/releases/tag/v1.0.0
