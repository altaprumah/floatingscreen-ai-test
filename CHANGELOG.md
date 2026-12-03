# Changelog

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id-ID/1.1.0/)
dan penomoran versi [Semantic Versioning](https://semver.org/lang/id/).

## [Belum dirilis]

## [2.2.1] - 2026-12-04
### Diperbaiki
- **Pertanyaan lanjutan selalu gagal** dengan pesan "Cannot send a request, as the client has been closed". Koneksi Gemini tertutup begitu jawaban pertama selesai; kini koneksi dijaga tetap hidup selama chat dipakai.
### Diubah
- Jendela Pengaturan kini berbentuk kotak yang bisa di-scroll (roda mouse atau scrollbar), dengan tombol **Simpan** dan **Batal** yang selalu terlihat di bagian bawah.
- Roda mouse di atas dropdown, kolom angka, dan slider menggulung halaman, bukan mengubah nilainya.

## [2.2.0] - 2026-12-03
### Ditambahkan
- **Toolbar bergambar** di bawah title bar: Scan layar, Scan area, Konversi (ikon digambar lewat kode, tanpa file gambar tambahan).
- **Converter file ke Markdown** dengan seret & lepas atau pilih file: PDF, DOCX, PPTX, XLSX, CSV/TSV, JSON, TXT (lokal), serta gambar dan PDF scan (lewat Gemini).
- Konversi banyak file sekaligus, tombol Salin / Simpan .md, dan opsi simpan otomatis di samping file asli.
- Hotkey baru `Ctrl+Alt+C` dan menu tray "Converter file…".
### Diubah
- Logika konversi dipisah ke `converters.py`. Dependensi baru: pypdf, python-docx, python-pptx, openpyxl, tkinterdnd2.
- `build.bat` memasang dependensi dari `requirements.txt`.

## [2.1.0] - 2026-12-03
### Ditambahkan
- **Pilih area layar** (`Ctrl+Alt+S` / menu tray): seret untuk memilih bagian layar yang dikirim ke AI.
- **Tanya lanjutan:** kolom input di jendela untuk bertanya susulan dengan konteks screenshot yang sama.
- Hotkey baru "Tanya area layar" yang bisa diubah di Pengaturan.
### Diperbaiki
- Kursor pegangan resize kini portabel (sebelumnya hanya valid di Windows).

## [2.0.0] - 2026-12-03
### Ditambahkan
- Ikon system tray (tampil/sembunyi, ganti mode, pengaturan, keluar).
- Jendela Pengaturan: API key, model, hotkey (perekam tombol), transparansi, ukuran font, tombol **Tes koneksi**.
- Tiga mode jawaban: Direct, Jelaskan, Terjemah.
- Jendela bisa digeser dan di-resize; posisi dan ukuran diingat.
- Tombol Salin, ukuran font A−/A+, animasi memproses, efek fade-in.
- Opsi auto-copy, auto-sembunyi, dan jalan otomatis saat Windows start.
- Cek update otomatis lewat GitHub Releases.
- Build `.exe` tanpa terminal (`build.bat`) dan rilis otomatis lewat GitHub Actions.
### Diubah
- Pesan error API dibuat lebih jelas.
- Sisa format markdown pada jawaban dibersihkan otomatis.

## [1.0.0]
- Versi awal: hotkey global, screenshot layar, jawaban Gemini di jendela melayang.
