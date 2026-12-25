# Security policy

## Scope and guarantees

- **No executable payloads in release archives:** `cd-id-mod package` blocks `.dll`, `.asi`, `.exe`, `.so`, `.dylib`, `.bat`, `.cmd`, `.ps1`, and `.sh` files from entering release ZIPs.
- **No vanilla archive tampering:** Runtime deployment stages `.paloc` tables and `manifest.tsv` under `bin64/cdumm/` (and `cd-id-mod install-runtime` places `winmm.dll` and `CdummRuntime.asi` in `bin64/`), leaving all vanilla `.paz`, `.pamt`, and `meta/` files untouched.
- **No telemetry or network calls:** The localization data files (`.paloc`) are static UTF-8 string tables with zero executable code.
- **No copyrighted game assets in Git:** Portable translation snapshots in `translations/` store only SHA-256 hashes of source strings alongside original Bahasa Indonesia text.

## Supported versions

| Version | Target Crimson Desert build | Supported |
| :--- | :--- | :--- |
| `1.0.x` | `2.07.03` (Steam build `27471360`) | Yes |

## Reporting a vulnerability

If you find a path traversal bug, unsafe symlink handling, manifest validation bypass, or archive integrity issue in the Python toolchain, report it privately via GitHub Security Advisories on `aldiz1711/crimson-desert-id-mod` rather than opening a public issue. Include reproduction steps and the affected file path.
