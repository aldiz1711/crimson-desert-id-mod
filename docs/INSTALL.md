# Installation and uninstall guide

This guide covers installing and uninstalling the Bahasa Indonesia localization mod on Crimson Desert `2.07.03` (Steam build `27471360`).

## Requirements

- Crimson Desert updated to version `2.07.03` (Steam build `27471360`).
- [CDUMM (Crimson Desert Ultimate Mods Manager)](https://www.nexusmods.com/crimsondesert/mods/207), which provides `CdummRuntime.asi` and `winmm.dll`.
- Game text language set to English in Steam (CDUMM also auto-retargets `.paloc` files if your Steam language is set differently).

## Windows installation with CDUMM (recommended)

1. Download `CrimsonDesert-BahasaIndonesia-StoryAndHints-v1.0.0-build27471360.zip` (or `StoryOnly` for dialogue only) from [NexusMods](https://www.nexusmods.com/crimsondesert/mods/5219) or [GitHub Releases](https://github.com/aldiz1711/crimson-desert-id-mod/releases).
2. Install and open **CDUMM**.
3. Open **Settings > Game** and enable **Runtime plugin**. This setting is required on game `2.07.03` because `meta/0.papgt` is cryptographically signed.
4. Drag and drop the downloaded ZIP archive onto the CDUMM window (or use **Mod Manager Download** on NexusMods).
5. Enable the mod card and click **Apply**.
6. Launch Crimson Desert.

## Linux and Steam Deck (Steam Proton)

Crimson Desert runs under Steam Proton on Linux and Steam Deck. Two installation paths work:

### Option A: CDUMM under Wine + Steam Proton

1. Run CDUMM under Wine and install the `StoryAndHints` ZIP with **Settings > Game > Runtime plugin** enabled, then click **Apply**.
2. In Steam, open **Crimson Desert > Properties > General > Launch Options** and set:
   ```text
   WINEDLLOVERRIDES="winmm=n,b" %command%
   ```
3. Launch the game.

### Option B: Manual Runtime Bundle or CLI (no Wine needed for CDUMM)

1. Place `CdummRuntime.asi` and `winmm.dll` from [CDUMM](https://github.com/faisalkindi/CrimsonDesert-UltimateModsManager) inside `<Crimson Desert>/bin64/`.
2. Extract `CrimsonDesert-BahasaIndonesia-ManualRuntime-v1.0.0-build27471360.zip` into your Crimson Desert root folder so `bin64/cdumm/manifest.tsv` and `bin64/cdumm/files/gamedata/stringtable/binary__/eng/*.paloc` are in place.
3. In Steam, open **Crimson Desert > Properties > General > Launch Options** and set:
   ```text
   WINEDLLOVERRIDES="winmm=n,b" %command%
   ```
4. Launch the game.

### Option C: Build and install from source on Linux

1. Copy `CdummRuntime.asi` and `winmm.dll` from [CDUMM](https://github.com/faisalkindi/CrimsonDesert-UltimateModsManager) into `vendor/runtime/` (excluded from Git; alternatively pass `--vendor-dir <dir>` to `install-runtime`).
2. Build and install the runtime bundle:
   ```bash
   uv sync
   uv run cd-id-mod sync --scope config/scope_full_story_hints.json
   uv run cd-id-mod load-snapshot --in-file translations/full_story_hints_id.jsonl.gz
   uv run cd-id-mod build --scope config/scope_full_story_hints.json --out-dir dist/build-27471360-full-story-hints
   uv run cd-id-mod install-runtime --stage-dir dist/build-27471360-full-story-hints
   ```
3. In Steam, open **Crimson Desert > Properties > General > Launch Options** and set:
   ```text
   WINEDLLOVERRIDES="winmm=n,b" %command%
   ```
4. Launch the game.

## Verify the mod is active

After launching the game to the main menu or loading a save, open `<Crimson Desert>/bin64/cdumm/runtime.log`. Confirm these two lines appear:

```text
build gate passed: game 2.07.03 matches the manifest
counts: open served=16 fallback=0 | ... | panics caught=0
```

For the `StoryOnly` variant, expect `open served=5 fallback=0`.

## Clean uninstall

None of the vanilla `.paz`, `.pamt`, or `meta/` files are modified by this mod.

- **With CDUMM:** disable the mod and click **Apply** (or click **Revert to Vanilla**).
- **Manual uninstall:** delete `<Crimson Desert>/bin64/cdumm/manifest.tsv` and `<Crimson Desert>/bin64/cdumm/files/`.
- **With CLI:** run `uv run cd-id-mod uninstall-runtime` (add `--remove-loader` to also remove `CdummRuntime.asi` and `winmm.dll`).

## Troubleshooting

- **Game text is still English on Linux / Steam Deck:** verify Steam Launch Options contains `WINEDLLOVERRIDES="winmm=n,b" %command%` and check if `bin64/cdumm/runtime.log` was created. If `runtime.log` does not exist, `winmm.dll` was not loaded.
- **`build gate failed` in `runtime.log`:** Steam updated Crimson Desert past `2.07.03`. `CdummRuntime.asi` automatically falls back to vanilla files so the game will not crash. Check [GitHub Releases](https://github.com/aldiz1711/crimson-desert-id-mod/releases) for an updated build.
- **Steam Verify Game Files:** verifying files in Steam will not break anything, and if needed you can simply click **Apply** in CDUMM again.
