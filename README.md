# Floating AI Assistant

![Release](https://img.shields.io/github/v/release/USERNAME/floating-ai)
![License](https://img.shields.io/github/license/USERNAME/floating-ai)
![Platform](https://img.shields.io/badge/platform-Windows-blue)

Asisten AI melayang untuk layarmu: **tekan hotkey, program mengambil screenshot, lalu jawaban Gemini muncul di jendela kecil yang selalu berada di atas.** Cocok untuk membaca, menerjemahkan, dan memahami apa pun yang tampil di layar.

*English: a lightweight, hotkey-triggered floating screen assistant for Windows, powered by the Google Gemini API.*

## Fitur

- **Hotkey global** (bawaan `Ctrl+Alt+A`) → screenshot → jawaban AI di jendela melayang
- **Pilih area layar** (`Ctrl+Alt+S`): seret mouse untuk memilih bagian layar saja, jadi hasilnya lebih akurat dan lebih cepat
- **Tanya lanjutan:** ketik pertanyaan susulan di jendela (mis. "jelaskan kenapa"), AI tetap ingat layar tadi
- **Tiga mode:** Direct (jawaban singkat), Jelaskan (jawaban + alasan), Terjemah (terjemahan teks di layar)
- **Jendela nyaman:** bisa digeser dan di-resize, transparan, ukuran font bisa diatur, tombol Salin, auto-sembunyi
- **System tray:** kontrol penuh tanpa membuka terminal
- **Pengaturan lengkap:** API key, model, hotkey (cukup tekan kombinasinya), tampilan, tombol *Tes koneksi*
- **Jalan otomatis** saat Windows start (opsional) dan **cek update** otomatis
- Ringan, tanpa instalasi: cukup satu file `.exe`

## Unduh dan pakai (Windows)

1. Buka halaman [**Releases**](https://github.com/altaprumah/floatingscreen-ai-test/releases) dan unduh `FloatingAI.exe`.
2. Klik dua kali. Ikon akan muncul di system tray (dekat jam; klik panah `^` jika tersembunyi).
3. Saat pertama dibuka, jendela **Pengaturan** muncul. Tempel API key Gemini kamu, klik **Tes koneksi**, lalu **Simpan**.
4. Tampilkan sesuatu di layar dan tekan `Ctrl+Alt+A`.

### Mendapatkan API key

Buat API key di [Google AI Studio](https://aistudio.google.com/apikey). Ada kuota gratis, tetapi batas dan harganya ditentukan Google dan bisa berubah.

## Hotkey bawaan

| Hotkey | Fungsi |
| --- | --- |
| `Ctrl+Alt+A` | Screenshot layar penuh dan minta jawaban AI |
| `Ctrl+Alt+S` | Pilih area layar, lalu minta jawaban AI |
| `Ctrl+Alt+H` | Tampilkan / sembunyikan jendela |
| `Ctrl+Alt+M` | Ganti mode (Direct → Jelaskan → Terjemah) |
| `Ctrl+Alt+Q` | Keluar |

Semua hotkey bisa diubah di **Pengaturan (⚙)**.

## Privasi dan keamanan

- **Setiap kali kamu menekan hotkey, screenshot (layar utama penuh atau area yang kamu pilih) dikirim ke Google Gemini API.** Pertanyaan lanjutan memakai konteks screenshot yang sama. Jangan gunakan saat ada informasi sensitif di layar (kata sandi, data pribadi, dokumen rahasia).
- API key disimpan sebagai **teks biasa** di `%APPDATA%\FloatingAI\config.json`. Jangan membagikan file itu, dan jangan menulis API key langsung di kode.
- Program tidak mengirim data ke server lain selain Google (untuk jawaban) dan GitHub (untuk cek update, bisa dimatikan di Pengaturan).

## Jalankan dari source

Butuh Python 3.10+ di Windows.

```bash
git clone https://github.com/USERNAME/floating-ai.git
cd floating-ai
pip install -r requirements.txt
python floating_ai.py
```

## Build `.exe` sendiri

Klik dua kali `build.bat` (atau jalankan dari terminal). Hasilnya ada di `dist\FloatingAI.exe`.

Rilis resmi dibangun otomatis oleh GitHub Actions, lihat [RELEASING.md](RELEASING.md).

## Pemecahan masalah

| Masalah | Solusi |
| --- | --- |
| Error `404 NOT_FOUND` / model tidak ditemukan | Google sesekali menghentikan model lama. Ganti nama model di Pengaturan, lalu klik **Tes koneksi**. |
| Hotkey tidak bereaksi | Mungkin bentrok dengan aplikasi lain. Ubah hotkey di Pengaturan. |
| Windows SmartScreen / antivirus memberi peringatan | `.exe` belum ditandatangani digital, dan program memakai hotkey global sehingga kadang dicurigai. Bandingkan checksum SHA256 di halaman Release, atau jalankan dari source. |
| Ikon tray tidak terlihat | Klik panah `^` di taskbar, atau seret ikon ke area utama. |
| Terjadi error yang tidak jelas | Lihat log di `%APPDATA%\FloatingAI\app.log`. |

Linux dan macOS belum didukung secara resmi (hotkey global dan tray bergantung pada sistem).

## Berkontribusi

Issue dan pull request sangat diterima. Untuk perubahan besar, buka issue dulu agar kita bisa diskusi. Perubahan yang terlihat pengguna dicatat di [CHANGELOG.md](CHANGELOG.md).

## Catatan penggunaan

Program ini adalah alat bantu membaca, menerjemahkan, dan memahami isi layar. Kamu bertanggung jawab atas cara memakainya. Patuhi aturan platform, sekolah, kampus, dan ujian yang kamu ikuti: banyak ujian melarang bantuan AI, dan pelanggaran integritas akademik dapat berujung sanksi. Jawaban AI bisa keliru, jadi periksa kembali sebelum dipakai. Penulis tidak bertanggung jawab atas penyalahgunaan program ini.

## Lisensi

[MIT](LICENSE)
