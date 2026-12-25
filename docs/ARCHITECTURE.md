# Technical architecture

This document explains why `crimson-desert-id-mod` uses runtime table serving, how Crimson Desert `2.07.03` stores localization data, and how the toolchain keeps UI labels in stock English.

## Why runtime serving instead of archive patching

Starting with Crimson Desert `2.04+` (including `2.07.03`, Steam build `27471360`), the game cryptographically signs `meta/0.papgt` with a 64-byte trailer. Rewriting `.paz` or `.pamt` archive indexes breaks signature verification and stops the game from launching.

Instead of patching archives on disk, this project produces decrypted `.paloc` containers and serves them through `CdummRuntime.asi` (MIT, developed by [CDUMM](https://github.com/faisalkindi/CrimsonDesert-UltimateModsManager)). `CdummRuntime.asi` hooks the game's `Package` virtual file loader at runtime, checks the running `CrimsonDesert.exe` PE header and `meta/0.paver` against `bin64/cdumm/manifest.tsv`, verifies every staged `.paloc` file by size and SHA-256, and serves only the 16 modded tables while passing all other files to vanilla archives untouched.

## Localization format in Crimson Desert 2.07.03

In `2.07.03`, each language group (`0019` through `0033`; `0020` is English) holds 45 separate `.paloc` tables at `gamedata/stringtable/binary__/<lang>/<name>.paloc`.

1. **Archive layer (`0020/0.pamt` + `0020/*.paz`):** Entries are ChaCha20-encrypted using a key and IV derived from Bob Jenkins `hashlittle` over the lowercase basename (`src/cd_id_mod/codec.py`).
2. **Container layer (`paloc`):** Once decrypted, each file has a 512-byte header (`b"paloc"`, `u32 zero=0`, `u32 body_size`, `u32 payload_size`, zero padding) followed by an LZ4 block.
3. **Record stream:** Decompressing the LZ4 block yields concatenated records `(u32 tag, u32 reserved, u32 key_len, utf8 key, u32 val_len, utf8 value)` ending in a 4-byte `u32 record_count` trailer.
4. **Mandatory round-trip check:** Before writing any staged file, `build_runtime_mod` (`src/cd_id_mod/builder.py`) re-parses the newly compressed `.paloc` container and asserts that every record count and string value matches byte-for-byte.

## Mixed-table selective filtering (`skipped_ui`)

Five tables (`sequencer.paloc`, `questdialog.paloc`, `narrationdialog.paloc`, `stageclosedialog.paloc`, `talktree.paloc`) are pure story and dialogue. Several gameplay tables (`ui.paloc`, `lookat.paloc`, `localstringinfo.paloc`, `quest.paloc`, `knowledge.paloc`, `patterndescription.paloc`, `gameadvice.paloc`) mix tutorials, lore prose, and quest sentences with short UI labels, button captions, item titles, and skill names.

`src/cd_id_mod/selector.py` applies deterministic per-table row policies during `cd-id-mod sync`:

- Rows matching tutorial hints, control prompts (`{Key:...}`, `{Interaction:...}`), quest objectives, crafting recipes, or codex prose enter the translation scope.
- Pure UI labels, item titles, and skill names are marked `skipped_ui` in SQLite (`work/translations.db`).
- During `cd-id-mod build`, every `skipped_ui` row is emitted with its exact stock English text. Across the 16 modified tables, 73,536 rows are translated and 39,298 rows stay untouched English.

## Translation store, token linting, and patch rebuilds

- **Portable snapshots (`translations/*.jsonl.gz`):** Git tracks only `(table, tag, key, sha, id, status, translator)` where `sha` is the SHA-256 hash of the English source string. Vanilla game text is never committed.
- **Hard token linter (`src/cd_id_mod/tokens.py`, `src/cd_id_mod/linter.py`):** Every technical token (`<br/>`, `{Key:...}`, `{StaticInfo:...}`, `{Interaction:...}`, `{Money:...}`, `{Param1}`, `%0`, `%0#`, `%%`, and emoji tags) must match in exact count and spelling before a batch can be imported or built.
- **Steam patch updates (`cd-id-mod rebuild`):** When a new Steam patch arrives, `rebuild` syncs the updated stock tables into SQLite. Rows whose `(table, tag, key, source_sha256)` are unchanged keep their existing Bahasa Indonesia translation automatically, removed keys are dropped, and only new or modified source lines are exported to `work/delta-batches/`.
