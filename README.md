# Crimson Desert Indonesian Story Mod

Bahasa Indonesia localization mod for Crimson Desert Enhanced (Steam build `27471360`, version `2.07.03`) that translates dialogue and story messages while keeping all UI, menus, items, and gameplay terms in English.

## Included Tier 1 tables (40,576 rows)

- `sequencer.paloc` (16,142 rows): main story and cutscene dialogue
- `questdialog.paloc` (22,334 rows): NPC quest and world conversations
- `narrationdialog.paloc` (1,860 rows): letters, notices, books, and lore notes
- `stageclosedialog.paloc` (65 rows): boss and stage closing dialogue
- `talktree.paloc` (175 rows): conversation topic branches

All 40 remaining tables (`ui.paloc`, `item.paloc`, `inventory.paloc`, `equiptype.paloc`, `multichange.paloc`, etc.) stay 100% untouched stock English.

## Architecture

Crimson Desert 2.07.03 signs `meta/0.papgt` with a 64-byte trailer, so archive index rewrites are rejected by the game. This toolchain builds decrypted `.paloc` containers for selected story tables and deploys them through the open-source `CdummRuntime.asi` runtime loader (`bin64/cdumm/files/` + `bin64/cdumm/manifest.tsv`), leaving all vanilla `.paz`, `.pamt`, and `meta/` files untouched.

## Install on Linux / Steam Proton

1. Run:
   ```bash
   uv sync
   uv run cd-id-mod sync
   uv run cd-id-mod load-snapshot --in-file translations/tier1_id.jsonl.gz
   uv run cd-id-mod build --out-dir dist/build-27471360-tier1
   uv run cd-id-mod install-runtime --stage-dir dist/build-27471360-tier1
   ```
2. In Steam, open **Crimson Desert > Properties > General > Launch Options** and set:
   ```text
   WINEDLLOVERRIDES="winmm=n,b" %command%
   ```
3. Launch the game. Confirm `bin64/cdumm/runtime.log` is created next to `CrimsonDesert.exe`.
4. To uninstall cleanly without touching vanilla files:
   ```bash
   uv run cd-id-mod uninstall-runtime
   ```

## Updating after a future Steam patch

```bash
uv run cd-id-mod rebuild
```

Unchanged `(table, tag, key, source_sha256)` entries are preserved automatically, obsolete keys are dropped, and only new or changed rows are exported into `work/delta-batches/`.

## Expanding to Tier 2 (optional)

`config/scope_tier2.json` defines optional story extensions (`quest.paloc`, `aidialog.paloc`, `globalgameevent.paloc`, `sublevel.paloc`). Run `uv run cd-id-mod sync --scope config/scope_tier2.json`, export scene batches with `uv run cd-id-mod export-batches --scope config/scope_tier2.json`, translate them using `scripts/translate_wave_workflow.py` (via `run_workflow` with `table_prefix`), and import with `uv run cd-id-mod import-dir`.
