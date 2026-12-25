# Crimson Desert Bahasa Indonesia Localization Mod

[Baca dalam Bahasa Indonesia](README.id.md)

[![CI](https://github.com/aldiz1711/crimson-desert-id-mod/actions/workflows/ci.yml/badge.svg)](https://github.com/aldiz1711/crimson-desert-id-mod/actions/workflows/ci.yml)
[![NexusMods](https://img.shields.io/badge/NexusMods-Mod%20%235219-DA8E35.svg)](https://www.nexusmods.com/crimsondesert/mods/5219)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Game Build](https://img.shields.io/badge/Crimson%20Desert-2.07.03%20%28build%2027471360%29-8B1E1E.svg)](docs/ARCHITECTURE.md)
[![Translated Rows](https://img.shields.io/badge/Translated-73%2C536%20rows-16A34A.svg)](#translation-scope)

Bahasa Indonesia localization mod and reproducible build toolchain for **Crimson Desert** (game version `2.07.03`, Steam build `27471360`).

This mod translates **73,536 rows** across story dialogue, cutscenes, control tutorials, mission objectives, quest logs, skill guides, crafting methods, and Pywel codex lore. Pure UI buttons, menus, item names, and skill names stay in English so in-game terms still match wikis, build guides, and community discussions.

## Screenshots

| Tutorial popup and quest tracker (UI titles stay English) | Cutscene dialogue (proper nouns preserved) |
| :---: | :---: |
| ![Tutorial popup and quest tracker in Bahasa Indonesia](assets/screenshots/01-tutorial-and-quest-tracker.jpg) | ![Black Bear dialogue subtitle in Bahasa Indonesia](assets/screenshots/02-story-dialogue-black-bear.jpg) |

## Quick install for players

> **Requires [CDUMM (Crimson Desert Ultimate Mods Manager)](https://www.nexusmods.com/crimsondesert/mods/207).** Crimson Desert `2.07.03` signs `meta/0.papgt`, so this mod loads at runtime via `CdummRuntime.asi` without modifying any vanilla game archive.

1. Download the latest `CrimsonDesert-BahasaIndonesia-StoryAndHints-v*.zip` from [NexusMods](https://www.nexusmods.com/crimsondesert/mods/5219) or [GitHub Releases](https://github.com/aldiz1711/crimson-desert-id-mod/releases).
2. Install and open **CDUMM**, then turn on **Settings > Game > Runtime plugin**.
3. Drag and drop the ZIP archive into CDUMM and click **Apply**.
4. **Linux and Steam Deck (Proton) only:** set Steam Launch Options for Crimson Desert to:
   ```text
   WINEDLLOVERRIDES="winmm=n,b" %command%
   ```
5. Launch Crimson Desert.

Full Windows, Linux/Steam Deck, manual install, and clean uninstall steps are in [docs/INSTALL.md](docs/INSTALL.md).

## Release variants

Three deterministic archives are built for each release (zero `.dll` or `.asi` binaries bundled):

| Archive | Tables | Translated rows | Use case |
| :--- | ---: | ---: | :--- |
| `StoryAndHints` (Main) | 16 of 45 | 73,536 | Recommended. Story dialogue, tutorials, hints, quest logs, and Pywel codex. |
| `StoryOnly` (Lite) | 5 of 45 | 40,576 | Story and dialogue only. Tutorials, hints, and codex stay English. |
| `ManualRuntime` | 16 of 45 | 73,536 | Pre-staged `bin64/cdumm/` files and `manifest.tsv` for manual `CdummRuntime.asi` setups. |

## Translation scope

Translated row totals (`73,536` full scope, `40,576` Tier 1) are verified offline by `tests/test_snapshots.py`. The `skipped_ui` counts come from building against Crimson Desert `2.07.03` (`BUILD-REPORT.md`).

| Group | Tables | Translated rows | Kept English (`skipped_ui`) |
| :--- | :--- | ---: | ---: |
| Story and dialogue (Tier 1) | `sequencer.paloc`, `questdialog.paloc`, `narrationdialog.paloc`, `stageclosedialog.paloc`, `talktree.paloc` | 40,576 | 0 |
| Tutorials and combat hints | `gameadvice.paloc`, `failmessage.paloc`, `sublevel.paloc`, `symboltext.paloc`, `ui.paloc`, `patterndescription.paloc`, `lookat.paloc` | 1,313 | 2,790 |
| Quests, codex, and world events | `localstringinfo.paloc`, `quest.paloc`, `knowledge.paloc`, `globalgameevent.paloc` | 31,647 | 36,508 |
| **Total modified (16 of 45)** | **16 tables (`config/scope_full_story_hints.json`)** | **73,536** | **39,298** |

The remaining 29 tables (`item.paloc`, `inventory.paloc`, `equiptype.paloc`, `multichange.paloc`, and other pure UI or data tables) stay 100% vanilla English.

## Reporting mistranslations or contributing

Found a typo, awkward line, or broken placeholder in game? Open a [Translation Fix issue](https://github.com/aldiz1711/crimson-desert-id-mod/issues/new?template=translation_typo.yml) or read [docs/TRANSLATION_GUIDE.md](docs/TRANSLATION_GUIDE.md) to submit a Pull Request.

## Developer toolchain

This repository stores **only original Bahasa Indonesia translations** keyed by SHA-256 of the source text (`translations/*.jsonl.gz`). No copyrighted vanilla game archives or English source strings are redistributed in Git.

```bash
uv sync
uv run pytest -v
uv run cd-id-mod sync --scope config/scope_full_story_hints.json
uv run cd-id-mod load-snapshot --in-file translations/full_story_hints_id.jsonl.gz
uv run cd-id-mod build --scope config/scope_full_story_hints.json --out-dir dist/build-27471360-full-story-hints
uv run cd-id-mod build --scope config/scope_tier1.json --out-dir dist/build-27471360-tier1
uv run cd-id-mod package --version 1.0.0 --full-stage dist/build-27471360-full-story-hints --tier1-stage dist/build-27471360-tier1
```

To update after a future Steam patch without losing existing work:

```bash
uv run cd-id-mod rebuild --scope config/scope_full_story_hints.json --out-dir dist/build-27471360-full-story-hints
```

## Documentation

- [Installation and rollback guide](docs/INSTALL.md)
- [Technical architecture and PALOC format](docs/ARCHITECTURE.md)
- [Translation contribution and typo reporting guide](docs/TRANSLATION_GUIDE.md)
- [Contributing guidelines](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md)
- [Security policy](SECURITY.md)

## Credits and license

- Runtime loader and `CdummRuntime.asi` architecture by [faisalkindi/CrimsonDesert-UltimateModsManager (CDUMM)](https://github.com/faisalkindi/CrimsonDesert-UltimateModsManager) (MIT License).
- `winmm.dll` ASI loader via [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader).
- Project code and original Bahasa Indonesia translations are licensed under the [MIT License](LICENSE).
