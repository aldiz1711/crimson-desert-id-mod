# Panduan Gaya Terjemahan Petunjuk Game Crimson Desert (Bahasa Indonesia)

## Tujuan
Menghasilkan teks petunjuk permainan, tutorial tombol, pesan peringatan, instruksi misi, panduan skill, dan artikel kodeks yang sangat jelas, ringkas, alami, dan langsung bisa dipahami saat bermain, sementara menu UI, nama item, dan nama skill tetap sinkron dengan Bahasa Inggris.

## Aturan wajib (keras)
1. **Token teknis mutlak utuh.** Pertahankan PERSIS setiap `<br/>`, `{Key:...}`, `{key:...}`, `{StaticInfo:...}`, `{Staticinfo:...}`, `{staticInfo:...}`, `{Interaction:...}`, `{Money:...}`, `{Param1}`, `{|Param1|}`, `{Param2}`, `{RepeatTick}`, `{emoji:...}`, `{EmojiTextureID ...}`, `%0`, `%0#`, `%1`, `%2`, `%3`, `%4`, `%%`. Jangan ubah kapitalisasi, tanda kurung, atau jumlahnya.
2. **Nama diri & istilah UI tetap jelas.**
   - Pertahankan nama tokoh, wilayah, dan faksi dari `config/glossary.toml` (`Pywel`, `Pailune`, `Greymanes`, `Black Bears`, `Abyss`, `Kliff`, `Calphade`, `Hernand`, `Demeniss`, `Delesyia`, `Solumen`, dll.).
   - Jika baris merujuk nama skill spesifik atau nama fitur/menu UI Inggris (seperti `Super Armor`, `Guard`, `Parry` jika menjadi istilah stat/efek, atau nama jurus seperti `Draconic Retribution`, `Half Moon Slash`, `Breeze Step`), pertahankan nama jurus dalam Inggris lalu terjemahkan penjelasan cara pakai/efeknya dalam Bahasa Indonesia yang jernih.
3. **Bahasa instruksi ringkas dan aktif.**
   - Gunakan kalimat perintah langsung: `Tekan {Key:...}`, `Tahan {Key:...}`, `Bidik lalu tekan...`, `Tidak dapat menunggangi tunggangan di dalam kota.`
   - Gunakan `kamu` untuk petunjuk tutorial dan objektif pemain (konsisten, hangat, tidak kaku seperti `Anda`).
   - Untuk artikel kodeks/lore di `knowledge.paloc` dan ringkasan misi di `quest.paloc`, gunakan Bahasa Indonesia naratif baku yang mengalir, setara standar novel fantasi gelap.
   - Untuk format resep/crafting `[Crafting Method]`, gunakan `[Cara Pembuatan]`, `Alat:`, `Bahan:`.
4. **Ringkas untuk kotak layar.** Jaga panjang terjemahan sekitar 0,8x sampai 1,35x panjang Inggris agar tidak meluber dari jendela tutorial atau pelacak misi.
