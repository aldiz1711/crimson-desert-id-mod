# Crimson Desert Indonesian Story & Hints Mod

Bahasa Indonesia localization mod for Crimson Desert Enhanced (Steam build `27471360`, version `2.07.03`) that translates story dialogue, game tutorials, control hints, mission instructions, quest summaries, and Pywel codex lore while keeping pure UI buttons, menus, item names, and skill names in English.

## Included scope (`config/scope_full_story_hints.json`, 16 of 45 tables)

- **Story & dialogue (Tier 1, 5 tables, 40,576 rows):** `sequencer.paloc` (16,142), `questdialog.paloc` (22,334), `narrationdialog.paloc` (1,860), `stageclosedialog.paloc` (65), `talktree.paloc` (175).
- **Hints Core (7 tables, 1,313 hint rows; 2,790 UI labels kept English):** `gameadvice.paloc` (37), `failmessage.paloc` (18), `sublevel.paloc` (3), `symboltext.paloc` (273), `ui.paloc` (541 tutorial rows only; 1,988 menu/item labels untouched English), `patterndescription.paloc` (234 combo/effect rows), `lookat.paloc` (207 Sealed Artifact riddles; 643 body-part labels untouched English).
- **Gameplay, Missions, Codex & World Events (4 tables, 31,645 rows; 36,510 UI/item/skill labels kept English):** `localstringinfo.paloc` (3,095 mission/action hints), `quest.paloc` (7,048 quest descriptions and action objectives), `knowledge.paloc` (21,201 skill guides, crafting methods, and codex articles; 21,218 item/skill titles untouched English), `globalgameevent.paloc` (301 world announcements).

All 29 remaining tables (`item.paloc`, `inventory.paloc`, `equiptype.paloc`, `multichange.paloc`, etc.) stay 100% untouched stock English.

## Architecture

Crimson Desert 2.07.03 signs `meta/0.papgt` with a 64-byte trailer, so archive index rewrites are rejected by the game. This toolchain builds decrypted `.paloc` containers for selected tables and deploys them through the open-source `CdummRuntime.asi` runtime loader (`bin64/cdumm/files/` + `bin64/cdumm/manifest.tsv`), leaving all vanilla `.paz`, `.pamt`, and `meta/` files untouched.

Mixed tables use deterministic row policies (`src/cd_id_mod/selector.py`) marking pure UI/item/skill labels as `skipped_ui` in SQLite so they always build back with their exact stock English text.

## Install on Linux / Steam Proton

1. Run:
   ```bash
   uv sync
   uv run cd-id-mod sync --scope config/scope_full_story_hints.json
   uv run cd-id-mod load-snapshot --in-file translations/full_story_hints_id.jsonl.gz
   uv run cd-id-mod build --scope config/scope_full_story_hints.json --out-dir dist/build-27471360-full-story-hints
   uv run cd-id-mod install-runtime --stage-dir dist/build-27471360-full-story-hints
   ```
2. In Steam, open **Crimson Desert > Properties > General > Launch Options** and set:
   ```text
   WINEDLLOVERRIDES=winmm=n,b %command%
   ```
3. Launch the game. Confirm `bin64/cdumm/runtime.log` reports `open served=16 fallback=0 | panics caught=0`.
4. To uninstall cleanly without touching vanilla files:
   ```bash
   uv run cd-id-mod uninstall-runtime
   ```

## Updating after a future Steam patch

```bash
uv run cd-id-mod rebuild --scope config/scope_full_story_hints.json --out-dir dist/build-27471360-full-story-hints
```

Unchanged `(table, tag, key, source_sha256)` entries and `skipped_ui` rows are preserved automatically, obsolete keys are dropped, and only new or changed rows are exported into `work/delta-batches/`.

## Translating new deltas efficiently

Use `scripts/translate_efficient_workflow.py` (via `run_workflow`) which runs zero-tool single-turn batches with local Python validation and surgical error-only retries, reducing token usage by ~7x per word compared to multi-turn tool-calling agents.
