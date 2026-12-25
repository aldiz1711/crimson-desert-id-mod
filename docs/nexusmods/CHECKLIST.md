# NexusMods publishing checklist

Use this checklist whenever publishing or updating the mod page on NexusMods.

1. Confirm `uv run ruff check src/ tests/ scripts/` and `uv run pytest -v` pass with 0 errors.
2. Run `uv run cd-id-mod package --version <ver> --game-build <game_ver> --steam-build-id <id> --full-stage dist/build-<id>-full-story-hints --tier1-stage dist/build-<id>-tier1`.
3. Verify `RELEASE-CHECKSUMS-SHA256.txt` matches the GitHub Release assets for the same tag.
4. On NexusMods (`https://www.nexusmods.com/games/crimsondesert?uploadMod=true`):
   - Populate Mod Name, Short Description (<= 350 chars), Game (`Crimson Desert`), and Category from `docs/nexusmods/metadata.json`.
   - Paste `docs/nexusmods/description.bbcode` into the Description tab.
   - Set Language Support to `Indonesian` and apply Tags.
   - Set Permissions to Open Source / MIT and add Requirement: `CDUMM - Crimson Desert Mods Manager` (`mods/207`).
   - Upload Main File (`StoryAndHints`) and Optional Files (`StoryOnly`, `ManualRuntime`) with version and descriptions from `metadata.json`.
   - Upload `assets/nexusmods/banner.jpg` as cover image and the 4 gallery images from `metadata.json`.
   - Verify the rendered draft preview, then publish.
5. After publishing, confirm the public NexusMods URL is linked in `README.md`, `README.id.md`, `pyproject.toml`, and GitHub repository homepage settings.
