# Crimson Desert Indonesian Story Mod

Bahasa Indonesia localization mod for Crimson Desert Enhanced (Steam build 27471360, version 2.07.03) that translates dialogue and story messages while keeping all UI, menus, items, and gameplay terms in English.

## Architecture

Crimson Desert 2.07.03 signs `meta/0.papgt` with a 64-byte trailer, so archive index rewrites are rejected by the game. This mod builds decrypted `.paloc` containers for selected story tables only and deploys them through the open-source `CdummRuntime.asi` runtime loader (`bin64/cdumm/files/` + `bin64/cdumm/manifest.tsv`), leaving all vanilla `.paz`, `.pamt`, and `meta/` files untouched.

## Quick start

```bash
uv sync
uv run pytest
uv run cd-id-mod --help
```
