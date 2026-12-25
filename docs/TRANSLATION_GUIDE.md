# Translation contribution guide

This guide explains how to report mistranslations or submit Bahasa Indonesia translation improvements.

## Option 1: Report a typo or awkward line (no coding needed)

1. Open the [Translation Fix issue form](https://github.com/aldiz1711/crimson-desert-id-mod/issues/new?template=translation_typo.yml).
2. Paste the Indonesian line you saw in game (or attach a screenshot).
3. Include the English line if you know it, plus your suggested Indonesian revision.

## Option 2: Submit a translation Pull Request

### Mandatory style and glossary rules

Read these three files before editing any string:

- [config/glossary.toml](../config/glossary.toml): proper nouns that must stay in English (`Pywel`, `Pailune`, `Greymanes`, `Black Bears`, `Kliff`, `Calphade`, `Hernand`, `Demeniss`, `Delesyia`, `Solumen`, `Abyss`, and others) plus preferred dark-fantasy Indonesian nouns (`House` -> `Wangsa`, `Armor` -> `zirah`, `Smithy` -> `bengkel pandai besi`, `Mercenary` -> `tentara bayaran`, `Knight` -> `ksatria`).
- [config/style_guide.md](../config/style_guide.md): register rules for story dialogue (`aku`/`kau` for Kliff and peers, formal register for nobility and decrees).
- [config/style_guide_hints.md](../config/style_guide_hints.md): concise imperative voice (`Tekan {Key:...}`, `kamu`) for tutorials, mission objectives, and codex entries.

### Technical token rules (strict)

Never edit, remove, reorder, or change the capitalization of technical tokens:

- Line breaks: `<br/>`
- Key and interaction icons: `{Key:...}`, `{key:...}`, `{Interaction:...}`
- Dynamic game references: `{StaticInfo:...}`, `{Staticinfo:...}`, `{staticInfo:...}`, `{Money:...}`, `{Param1}`, `{|Param1|}`, `{Param2}`, `{RepeatTick}`, `{emoji:...}`, `{EmojiTextureID ...}`
- Format specifiers: `%0`, `%0#`, `%1`, `%2`, `%3`, `%4`, `%%`

### Workflow with local Crimson Desert install

1. Sync your local SQLite store and load the current snapshot:
   ```bash
   uv sync
   uv run cd-id-mod sync --scope config/scope_full_story_hints.json
   uv run cd-id-mod load-snapshot --in-file translations/full_story_hints_id.jsonl.gz
   ```
2. Update the target row(s) in `work/translations.db` (or via `cd-id-mod import-batch`), then audit the full scope:
   ```bash
   uv run cd-id-mod audit --scope config/scope_full_story_hints.json
   ```
   The audit must exit 0 with 0 errors.
3. Export the updated portable snapshot(s):
   ```bash
   uv run cd-id-mod export-snapshot --scope config/scope_full_story_hints.json --out translations/full_story_hints_id.jsonl.gz
   uv run cd-id-mod export-snapshot --scope config/scope_tier1.json --out translations/tier1_id.jsonl.gz
   ```
4. Verify offline tests and lint pass before opening your PR:
   ```bash
   uv run ruff check src/ tests/ scripts/
   uv run pytest -v
   ```
