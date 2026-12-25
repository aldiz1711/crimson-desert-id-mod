# Mod Lokalisasi Bahasa Indonesia Crimson Desert

[Read in English](README.md)

[![CI](https://github.com/aldiz1711/crimson-desert-id-mod/actions/workflows/ci.yml/badge.svg)](https://github.com/aldiz1711/crimson-desert-id-mod/actions/workflows/ci.yml)
[![NexusMods](https://img.shields.io/badge/NexusMods-Mod%20%235219-DA8E35.svg)](https://www.nexusmods.com/crimsondesert/mods/5219)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Game Build](https://img.shields.io/badge/Crimson%20Desert-2.07.03%20%28build%2027471360%29-8B1E1E.svg)](docs/ARCHITECTURE.md)
[![Translated Rows](https://img.shields.io/badge/Terjemahan-73.536%20baris-16A34A.svg)](#cakupan-terjemahan)

Mod terjemahan Bahasa Indonesia dan toolchain build open-source untuk **Crimson Desert** (versi game `2.07.03`, Steam build `27471360`).

Mod ini menerjemahkan **73.536 baris teks** yang mencakup dialog cerita, cutscene, tutorial tombol, instruksi misi, ringkasan quest, panduan skill, cara crafting, serta artikel kodeks Pywel. Tombol menu UI murni, nama item, dan nama skill sengaja dipertahankan dalam Bahasa Inggris agar pemain tetap mudah mencocokkan nama item atau jurus dengan wiki dan panduan komunitas.

## Tangkapan layar in-game

| Tutorial kontrol dan pelacak misi (judul UI tetap Inggris) | Subtitle dialog cerita (nama diri Pywel tetap utuh) |
| :---: | :---: |
| ![Tutorial kontrol dan pelacak misi Bahasa Indonesia](assets/screenshots/01-tutorial-and-quest-tracker.jpg) | ![Dialog Black Bear dalam Bahasa Indonesia](assets/screenshots/02-story-dialogue-black-bear.jpg) |

## Cara pasang cepat untuk pemain

> **Membutuhkan [CDUMM (Crimson Desert Ultimate Mods Manager)](https://www.nexusmods.com/crimsondesert/mods/207).** Versi `2.07.03` menandatangani indeks `meta/0.papgt`, sehingga mod ini dimuat saat runtime lewat `CdummRuntime.asi` tanpa menyentuh file arsip bawaan game.

1. Unduh file `CrimsonDesert-BahasaIndonesia-StoryAndHints-v*.zip` dari [NexusMods](https://www.nexusmods.com/crimsondesert/mods/5219) atau [GitHub Releases](https://github.com/aldiz1711/crimson-desert-id-mod/releases).
2. Pasang dan buka **CDUMM**, lalu aktifkan **Settings > Game > Runtime plugin**.
3. Tarik dan lepas file ZIP ke jendela CDUMM, lalu klik **Apply**.
4. **Khusus Linux dan Steam Deck (Proton):** buka **Steam > Crimson Desert > Properties > Launch Options** dan isi:
   ```text
   WINEDLLOVERRIDES="winmm=n,b" %command%
   ```
5. Jalankan game.

Panduan lengkap Windows, Linux/Steam Deck, pemasangan manual, serta pencopotan bersih tersedia di [docs/INSTALL.md](docs/INSTALL.md).

## Pilihan paket rilis

Setiap rilis menghasilkan tiga arsip ZIP deterministik tanpa membundel file `.dll` atau `.asi`:

| Paket | Tabel | Baris terjemahan | Kegunaan |
| :--- | ---: | ---: | :--- |
| `StoryAndHints` (Utama) | 16 dari 45 | 73.536 | Direkomendasikan. Dialog cerita, tutorial, petunjuk misi, quest, dan kodeks Pywel. |
| `StoryOnly` (Ringan) | 5 dari 45 | 40.576 | Hanya dialog dan narasi cerita. Tutorial, petunjuk, dan kodeks tetap Inggris. |
| `ManualRuntime` | 16 dari 45 | 73.536 | Bundel `bin64/cdumm/` dan `manifest.tsv` siap ekstrak untuk pemasangan manual tanpa GUI CDUMM. |

## Cakupan terjemahan

Total baris terjemahan (`73.536` cakupan penuh, `40.576` Tier 1) diverifikasi offline oleh `tests/test_snapshots.py`. Angka `skipped_ui` berasal dari build terhadap Crimson Desert `2.07.03` (`BUILD-REPORT.md`).

| Kelompok | Tabel | Baris diterjemahkan | Tetap Inggris (`skipped_ui`) |
| :--- | :--- | ---: | ---: |
| Cerita dan dialog (Tier 1) | `sequencer.paloc`, `questdialog.paloc`, `narrationdialog.paloc`, `stageclosedialog.paloc`, `talktree.paloc` | 40.576 | 0 |
| Tutorial dan petunjuk tempur | `gameadvice.paloc`, `failmessage.paloc`, `sublevel.paloc`, `symboltext.paloc`, `ui.paloc`, `patterndescription.paloc`, `lookat.paloc` | 1.313 | 2.790 |
| Misi, kodeks, dan world event | `localstringinfo.paloc`, `quest.paloc`, `knowledge.paloc`, `globalgameevent.paloc` | 31.647 | 36.508 |
| **Total dimodifikasi (16 dari 45)** | **16 tabel (`config/scope_full_story_hints.json`)** | **73.536** | **39.298** |

Sebanyak 29 tabel lainnya (`item.paloc`, `inventory.paloc`, `equiptype.paloc`, `multichange.paloc`, dan tabel UI murni lain) tetap 100% Bahasa Inggris bawaan game.

## Melaporkan salah terjemahan atau berkontribusi

Menemukan typo, kalimat janggal, atau istilah yang kurang pas di dalam game? Buka [formulir laporan terjemahan](https://github.com/aldiz1711/crimson-desert-id-mod/issues/new?template=translation_typo.yml) atau baca [docs/TRANSLATION_GUIDE.md](docs/TRANSLATION_GUIDE.md) untuk mengirim perbaikan langsung lewat Pull Request.

## Toolchain pengembang

Repositori ini **hanya menyimpan teks terjemahan Bahasa Indonesia orisinal** yang dipetakan lewat hash SHA-256 (`translations/*.jsonl.gz`). Tidak ada arsip game bawaan atau teks Inggris milik Pearl Abyss yang didistribusikan ulang di Git.

```bash
uv sync
uv run pytest -v
uv run cd-id-mod sync --scope config/scope_full_story_hints.json
uv run cd-id-mod load-snapshot --in-file translations/full_story_hints_id.jsonl.gz
uv run cd-id-mod build --scope config/scope_full_story_hints.json --out-dir dist/build-27471360-full-story-hints
uv run cd-id-mod build --scope config/scope_tier1.json --out-dir dist/build-27471360-tier1
uv run cd-id-mod package --version 1.0.0 --full-stage dist/build-27471360-full-story-hints --tier1-stage dist/build-27471360-tier1
```

Untuk memperbarui setelah patch Steam baru tanpa kehilangan terjemahan lama:

```bash
uv run cd-id-mod rebuild --scope config/scope_full_story_hints.json --out-dir dist/build-27471360-full-story-hints
```

## Dokumentasi

- [Panduan instalasi dan pencopotan](docs/INSTALL.md)
- [Arsitektur teknis dan format PALOC](docs/ARCHITECTURE.md)
- [Panduan kontribusi terjemahan](docs/TRANSLATION_GUIDE.md)
- [Panduan kontribusi kode](CONTRIBUTING.md)
- [Catatan perubahan](CHANGELOG.md)
- [Kebijakan keamanan](SECURITY.md)

## Kredit dan lisensi

- Mekanisme runtime loader `CdummRuntime.asi` oleh [faisalkindi/CrimsonDesert-UltimateModsManager (CDUMM)](https://github.com/faisalkindi/CrimsonDesert-UltimateModsManager) (Lisensi MIT).
- ASI loader `winmm.dll` oleh [Ultimate ASI Loader](https://github.com/ThirteenAG/Ultimate-ASI-Loader).
- Kode sumber proyek dan terjemahan Bahasa Indonesia dirilis di bawah [Lisensi MIT](LICENSE).
