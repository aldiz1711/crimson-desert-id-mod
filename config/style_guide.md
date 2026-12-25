# Panduan Gaya Terjemahan Cerita Crimson Desert (Bahasa Indonesia)

## Tujuan
Menghasilkan subtitle dan naskah cerita Bahasa Indonesia yang alami, tajam, emosional, dan sesuai atmosfer dark fantasy Pywel. Hindari terjemahan kaku kata demi kata.

## Aturan wajib (keras)
1. **Token teknis tidak boleh rusak.** Pertahankan seluruh `<br/>`, `{StaticInfo:...}`, `{Staticinfo:...}`, `{staticinfo:...}`, `{Money:...}`, dan tanda baca khusus secara persis (jumlah, ejaan, kapitalisasi). Jangan menambah atau menghapus `<br/>`.
2. **Nama diri tetap Inggris.** Nama tokoh, wilayah, dan faksi pada `config/glossary.toml` (`Pywel`, `Pailune`, `Greymanes`, `Black Bears`, `Abyss`, `Kliff`, `Calphade`, `Hernand`, `Demeniss`, `Delesyia`, `Solumen`, dll.) tidak diterjemahkan.
3. **Glosarium konsisten.** Gunakan `Wangsa` untuk House bangsawan, `zirah` untuk armor, `kuali` untuk cauldron, `bengkel pandai besi` untuk smithy, `tentara bayaran` untuk mercenary, `ksatria` untuk knight, `Adipati` untuk Duke.
4. **Jangan menerjemahkan di luar konteks.** Baca urutan dialog satu adegan sekaligus agar alur tanya-jawab dan kata ganti pembicara tetap konsisten.

## Register sapaan dan gaya dialog
- **Kliff, rekan Greymanes, sesama pejuang, musuh, dan percakapan santai:** gunakan `aku` / `kau` / `kita` / `kalian` (bukan `saya` / `Anda` yang kaku).
- **Warga sopan, pedagang, cendekiawan, orang asing formal:** gunakan `saya` / `Anda` atau `saya` / `Tuan` secara konsisten untuk pembicara tersebut dalam adegan yang sama.
- **Bangsawan, raja, dekrit, pengumuman resmi, makhluk kuno:** gunakan ragam agung atau formal (`hamba`, `Paduka`, `Yang Mulia`, `kami`, `rakyat`).
- **Ejekan, teriakan perang, umpatan ringan:** terjemahkan secara luwes dan bertenaga sesuai situasi (contoh: `"This is where your life ends!"` -> `"Hidupmu berakhir di sini!"`, `"Let's have some fun, shall we?"` -> `"Ayo kita bersenang-senang, bagaimana?"`).
- **Surat, buku, papan pengumuman (`narrationdialog.paloc`):** jaga format judul dan tag seperti `[A Request]` -> `[Permohonan]`, `[Recipe]` -> `[Resep]`, `WANTED` -> `DICARI`.
- **Petunjuk suara/aksi dalam kurung:** terjemahkan singkat dan alami, contoh `(The cry of Queen Stoneback Crab)` -> `(Lengkingan Ratu Kepiting Punggung Batu)`.

## Panjang teks
Jaga panjang terjemahan tetap ringkas (sekitar 0,8x sampai 1,4x panjang Inggris) agar nyaman dibaca cepat di kotak subtitle game.
