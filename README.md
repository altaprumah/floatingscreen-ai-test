# Floating AI Assistant

![Release](https://img.shields.io/github/v/release/altaprumah/floatingscreen-ai-test)
![License](https://img.shields.io/github/license/altaprumah/floatingscreen-ai-test)
![Platform](https://img.shields.io/badge/platform-Windows-blue)

Asisten AI melayang untuk layarmu: **tekan hotkey, program mengambil screenshot, lalu jawaban AI muncul di jendela kecil yang selalu berada di atas.** Cocok untuk membaca, menerjemahkan, dan memahami apa pun yang tampil di layar.

*English: a lightweight, hotkey-triggered floating screen assistant for Windows, powered by Google Gemini or any other AI provider you prefer.*

## Fitur

- **Hotkey global** (bawaan `Ctrl+Alt+A`) → screenshot → jawaban AI di jendela melayang
- **Tampilan modern dan mudah dipakai:** lima tab yang jelas (**Tanya**, **Chat**, **Konversi**, **Rapat**, **Tulis ulang**), tombol Scan yang besar, dan mode jawaban berupa tombol pilihan
- **Lima tema warna:** Obsidian Glass (bawaan), Putih, Abu-abu, Ungu, dan Biru Tua; ganti kapan saja di Pengaturan tanpa restart. Di Windows 11 tampilannya memakai efek kaca (sudut membulat, title bar gelap, latar semi-transparan)
- **Panduan untuk pengguna baru** yang muncul saat pertama kali dibuka, termasuk cara memasang API key
- **Converter file (seret & lepas) ala iLovePDF:** ke Markdown, ke PDF, gabung PDF, PDF → gambar/teks/Word (termasuk halaman hasil scan), **video → Markdown/teks/Word**, pisah, ambil halaman, putar, dan kompres PDF, tanpa perlu membuka website
- **Tulis ulang teks:** mode **Parafrase** dan **Humanize** (membuat tulisan terdengar lebih natural), dengan pilihan gaya dan bahasa hasil
- **Pilih area layar** (`Ctrl+Alt+S`): seret mouse untuk memilih bagian layar saja, jadi hasilnya lebih akurat dan lebih cepat
- **Tanya lanjutan:** ketik pertanyaan susulan di jendela (mis. "jelaskan kenapa"), AI tetap ingat layar tadi
- **Auto scan saat menggulir** (`Ctrl+Alt+W`): pantau layar otomatis — setiap kali kamu berhenti menggulir, layar dipotret dan dijawab, lalu berlanjut sampai kamu menekan **Stop auto scan** atau `Esc`. Cocok untuk membaca materi panjang atau e-book
- **Auto scan realtime:** layar dipantau terus-menerus, jadi jawaban langsung dibuat begitu isi layar berubah (soal baru muncul) tanpa perlu menggulir. Pilih mode **Realtime** atau **Saat menggulir** di Pengaturan
- **Rekam rapat (Google Meet / Zoom)**: selama jendela rapat aktif, layar dipotret berkala dan AI mengambil **teks rapat**
  (caption/slide); saat rapat selesai semuanya dirangkum jadi catatan `.md` + transkrip `.txt`. Bisa mulai otomatis, dan
  gambar tetap hanya di memori
- **API key disandikan** memakai Windows DPAPI (tidak lagi tersimpan sebagai teks biasa) — lihat [`SECURITY.md`](SECURITY.md)
- **Proteksi privasi aktif** — tutup area terlarang pada screenshot (KTP, chat pribadi, daftar nilai) dan sensor email/API key/nomor telepon/NIK otomatis **sebelum** dikirim; hasilnya dipulihkan lagi untukmu
- **Smart Context** — jawaban menyesuaikan aplikasi aktif: perbaikan kode siap salin di VS Code, rumus siap tempel di Excel, draf balasan sopan di email/chat, rangkuman materi saat menonton video
- **Referensi folder lokal** — tunjuk satu folder materi kuliah; jawaban Chat & Scan layar bisa merujuk dokumenmu sendiri (PDF/DOCX/PPTX/XLSX/CSV/MD/TXT) dengan menyebut nama filenya, tanpa mengunggah apa pun saat mengindeks
- **Jawaban muncul bertahap** (streaming) — tidak ada lagi layar kosong menunggu, teks langsung mengalir
- **Tombol Stop** untuk menghentikan jawaban AI kapan saja, dan jawaban dirender rapi (tebal, kode, daftar)
- **Chat serba bisa:** lampirkan potongan layar (tanpa simpan ke disk), tempel gambar `Ctrl+V`, hapus lampiran satu per satu, dan simpan transkrip percakapan jadi `.md`
- **Riwayat jawaban tersimpan & bisa dicari** — semua jawaban lama bisa dibuka lagi setelah program ditutup, lalu disalin atau disimpan sebagai `.md`
- **Tombol "Catat"** — ubah satu jawaban menjadi catatan belajar rapi (poin kunci, istilah penting, "Ingat") dan simpan otomatis sebagai file
- **Tab Chat dengan lampiran file** (baru, terpisah dari scan layar): tanya apa saja sambil melampirkan gambar, PDF, Word, PowerPoint, Excel, CSV, JSON, atau teks — bisa seret & lepas, dan percakapannya bersambung (AI ingat pesan sebelumnya)
- **Satu tingkat (Standar, Gemini 3.5 Flash Lite)** dan **penghitung token** di jendela, supaya kamu tahu pemakaian API-mu
- **Cepat & hemat:** jawaban Gemini tidak memakai mode "berpikir panjang", gambar dikirim 1280×720, koneksi dipakai ulang, dan **layar yang sama tidak dikirim dua kali** (jawaban dari cache, 0 token)
- **Ramah penyimpanan:** screenshot **tidak pernah ditulis ke disk** — hanya diproses di memori lalu dilepas, jadi tidak memakan ruang penyimpanan
- **Tiga mode:** Direct (jawaban singkat), Jelaskan (jawaban + alasan), Terjemah (terjemahan teks di layar)
- **Penjaga kuota harian:** hitung permintaan AI per hari, peringatan di tray saat sisa tinggal 20% atau habis, dan batas yang bisa diatur (0 = tanpa batas)
- **Konversi otomatis folder pengawas:** tunjuk satu folder, berkas baru langsung diubah (hasil di samping berkas asal) - berjalan lokal, **tanpa kuota**
- **Command palette `Ctrl+Alt+K`:** satu kotak untuk menjalankan aksi apa pun (scan, chat, rapat, 17 alat konversi, riwayat, pengaturan) tanpa mencari menu - pilih dengan Atas/Bawah, Enter untuk jalan
- **Scan hanya jendela aktif:** jawaban lebih akurat dan tidak ikut membaca jendela lain (bisa dimatikan di Pengaturan)
- **Jendela nyaman:** bisa digeser dan di-resize, transparan, ukuran font bisa diatur, tombol Salin, auto-sembunyi
- **System tray:** kontrol penuh tanpa membuka terminal
- **Pengaturan lengkap:** API key, model, hotkey (cukup tekan kombinasinya), tampilan, tombol *Tes koneksi*
- **Pembaruan otomatis** dari GitHub Releases (unduh, verifikasi checksum, pasang, restart sendiri) dan **changelog** di dalam program
- **Jalan otomatis** saat Windows start (opsional)
- **Ringan:** terhubung ke Gemini langsung lewat REST tanpa library AI tambahan, jadi pemakaian RAM dan ukuran `.exe` kecil
- Ringan, tanpa instalasi: cukup satu file `.exe`

## Memulai (tutorial)

### 1. Unduh dan buka

1. Buka halaman [**Releases**](https://github.com/altaprumah/floatingscreen-ai-test/releases) dan unduh `FloatingAI.exe`.
2. Klik dua kali. **Panduan** empat langkah muncul otomatis saat pertama kali dibuka, dan ikon program muncul di system tray (dekat jam; klik panah `^` jika tersembunyi).

### 2. Pasang API key Gemini (sekitar 3 menit)

Program ini memakai Gemini API milik akun Google-mu sendiri.

1. Buka [Google AI Studio](https://aistudio.google.com/apikey) (tombolnya ada di panduan) dan masuk dengan akun Google.
2. Pilih **Create API key** (Buat kunci API), pilih atau buat project, lalu salin kuncinya.
3. Tempel kuncinya di panduan (atau di **Pengaturan → Koneksi Gemini**), klik **Tes koneksi**, lalu lanjut/simpan.

**Perlu langganan Gemini Plus atau Pro?** Tidak. Langganan Google AI (Plus/Pro/Ultra) hanya berlaku di aplikasi Gemini dan situs AI Studio, sedangkan pemakaian API ditagih terpisah. Jadi langganan itu tidak diperlukan dan juga tidak membuka akses API. Akun yang memenuhi syarat biasanya mendapat free tier (gratis, kuota terbatas). Jika muncul pesan "free tier is not available", akunmu belum mendapat free tier: coba akun Google lain, atau isi kredit lewat bagian Billing di AI Studio (berbayar sesuai pemakaian). Syarat dan harga ditentukan Google dan bisa berubah. Jaga kerahasiaan API key-mu.

Rujukan resmi Google: [penagihan Gemini API](https://ai.google.dev/gemini-api/docs/billing) dan [paket Google AI](https://ai.google.dev/gemini-api/docs/google-ai-plans).

### 3. Pakai

- **Tab Tanya AI:** pilih **Mode jawaban** (Direct, Jelaskan, atau Terjemah), lalu klik **Scan layar** (seluruh layar) atau **Scan area** (pilih bagian tertentu). Jawabannya muncul di bawah; tanya lanjutan lewat kolom di bagian bawah.
- **Auto scan:** klik **Auto scan saat menggulir** (atau `Ctrl+Alt+W`). Pada mode **Realtime** (bawaan) layar dipantau terus-menerus: begitu isi layar berubah, jawaban langsung muncul tanpa perlu menggulir. Pada mode **Saat menggulir**, pemindaian terjadi setelah kamu berhenti menggulir. Tekan **Stop auto scan** atau `Esc` untuk mengakhiri. Jeda, mode, dan batas pindai diatur di Pengaturan → **Pindai otomatis**.
- **Tab Chat:** pilih tab **Chat**, tulis pertanyaan, dan lampirkan file bila perlu (tombol **Lampirkan** atau seret file ke jendela). Enter = kirim, Shift+Enter = baris baru, tombol **Bersihkan** untuk memulai percakapan baru. Cocok untuk membahas materi kuliah, meringkas PDF, atau menanyakan isi slide.
- **Tingkat & biaya:** Pengaturan → **Koneksi Gemini** untuk mengisi API key dan (opsional) mengubah **model** — bawaannya satu tingkat Standar (`gemini-3.6-flash`) dan melihat **token terpakai**. Token sesi ini juga tampil di pojok kanan bawah jendela.
- **Riwayat & Catat:** klik ikon **jam** di header jendela (atau menu tray → **Riwayat jawaban…**). Cari jawaban lama, lalu **Salin**, **Simpan .md…**, atau **Catat** untuk mengubahnya menjadi catatan belajar yang tersimpan di `Documents\FloatingAI`. Bisa dimatikan di Pengaturan → **Simpan riwayat jawaban**.
- **Privasi:** Pengaturan → **Privasi**. Aktifkan **Sensor otomatis teks sensitif** (email, token, API key, telepon, NIK) dan/atau **Tutup zona terlarang pada screenshot** — klik **Pilih zona terlarang…** lalu seret area yang ingin selalu ditutup. Status **Privasi ✓** muncul di footer.
- **Smart Context:** Pengaturan → centang **Sesuaikan jawaban dengan aplikasi aktif**. Jawaban otomatis menyesuaikan konteks (kode, spreadsheet, dokumen, pesan, video) dan konteksnya tampil di status.
- **Referensi lokal:** Pengaturan → **Referensi Lokal** → **Pilih folder…** (indeks dibuat otomatis, hanya file baru/berubah yang dibaca ulang). Di tab **Tanya** tersedia toggle cepat **Pakai referensi lokal**.
- **Tab Konversi:** seret file ke kotak, pilih tujuan di **Ubah ke**, hasilnya tersimpan di samping file asli.
- **Tab Tulis ulang:** tempel teks, pilih **Parafrase** atau **Humanize**, lalu klik **Tulis ulang**.
- **Tema warna:** Pengaturan (roda gigi di pojok kanan atas) → Tampilan → pilih Obsidian Glass, Putih, Abu-abu, Ungu, atau Biru Tua. Di tab yang sama ada **Efek kaca** (blur/acrylic) yang bisa dimatikan bila terasa berat.
- **Panduan** bisa dibuka lagi kapan saja lewat tombol **?** di jendela, menu ikon tray, atau Pengaturan → **Buka panduan**.

## Converter file (ala iLovePDF, berjalan di komputermu)

Klik **Konversi** di jendela (atau `Ctrl+Alt+C`), pilih tujuan di **"Ubah ke"**, lalu **seret file** ke kotak putus-putus (bisa banyak file sekaligus) atau klik kotak itu untuk memilih. Hasilnya disimpan **di samping file asli** dan tidak pernah menimpa file yang sudah ada; klik **Buka folder** untuk melihatnya.

| Alat | Menerima | Hasil |
| --- | --- | --- |
| Ke Markdown (.md) | PDF, Word, PowerPoint, Excel, CSV, JSON, TXT, gambar | Pratinjau teks, lalu Salin / Simpan .md |
| Ke PDF (satu per satu) | gambar, Word, PowerPoint, Excel, CSV, JSON, TXT, MD | `nama.pdf` |
| Gabung jadi satu PDF | PDF, gambar, Word, teks | `gabungan.pdf` |
| PDF → Gambar PNG / JPG | PDF | satu gambar per halaman, di folder baru |
| PDF → Teks / Word (teks saja) | PDF | `.txt` / `.docx` |
| Pisah PDF / Ambil halaman / Putar / Kompres | PDF | PDF baru (Ambil halaman: tulis mis. `1-3,5`) |

**Catatan kualitas**
- **Word / PowerPoint / Excel → PDF** memakai Microsoft Office jika terpasang, lalu LibreOffice. Jika keduanya tidak ada, program membuat versi sederhana (teks, judul, daftar, tabel; gambar dan tata letak asli tidak ikut), dan hasilnya diberi keterangan.
- **PDF → Word** hanya mengambil teks; gambar dan tata letak asli tidak dipertahankan.
- **PDF hasil scan dan gambar** dibaca lewat AI: pilih **Ke Markdown** (gambar otomatis, PDF scan centang "Pakai AI"). Hanya mode ini yang mengirim isi file ke Google; semua alat lain berjalan lokal.
- Belum ada: kunci/buka kunci PDF, watermark, nomor halaman, dan OCR yang menghasilkan PDF bisa dicari.

## Tulis ulang: Parafrase dan Humanize

Klik **Tulis ulang** di jendela (atau salin teks lalu tekan `Ctrl+Alt+R`, maka teksnya otomatis dimasukkan). Pilih **Mode**, **Gaya**, dan **Bahasa hasil**, lalu klik **Tulis ulang** (atau `Ctrl+Enter`). Hasilnya bisa **disalin** atau **dijadikan teks asli** untuk diolah lagi.

| Mode | Fungsi |
| --- | --- |
| Parafrase | Mengganti struktur kalimat dan pilihan kata dengan makna yang sama |
| Humanize (natural) | Memoles tulisan agar terdengar lebih natural: variasi panjang kalimat, mengurangi frasa klise dan penghubung yang berulang |

Gaya: Standar, Formal / akademik, Santai, Ringkas. Makna, fakta, angka, istilah teknis, kutipan, dan sitasi dipertahankan; program tidak menambahkan kesalahan ketik atau trik lain. Teks panjang (sampai 40.000 karakter) diproses per bagian dengan progres yang terlihat. Fitur ini membutuhkan API key dan mengirim teks yang kamu masukkan ke Google Gemini API.

**Penting:** mode ini memoles gaya tulisan dan **tidak menjamin hasilnya lolos detektor AI atau pemeriksa plagiarisme**. Detektor tidak selalu akurat, dan hasilnya tetap perlu kamu baca ulang.

## Pembaruan otomatis dan changelog

Saat dibuka, program memeriksa rilis terbaru di GitHub. Jika ada, muncul jendela berisi catatan perubahan dengan tombol **Perbarui sekarang** (unduh → verifikasi checksum SHA-256 → pasang → program restart sendiri), **Nanti**, atau **Lewati versi ini**. Di **Pengaturan** kamu bisa mengaktifkan **Pasang update otomatis** agar proses itu berjalan tanpa bertanya, atau mematikan pengecekan sama sekali. Menu tray **Cek update…** memeriksa kapan saja.

**Changelog** terbuka otomatis **hanya sekali**, saat pertama kali program berjalan setelah update. Setelahnya bisa dibuka lewat menu tray **Apa yang baru…** atau Pengaturan → **Lihat changelog**.

Syarat pembaruan otomatis: program berupa **`FloatingAI.exe` di Windows** (bukan dijalankan dari source), folder program **bisa ditulis** (jangan di `C:\Program Files`), dan repo/rilisnya **publik**. File hanya dipasang jika checksum-nya cocok, tetapi `.exe` belum ditandatangani digital. Jika syaratnya tidak terpenuhi, tombolnya menjadi **Buka halaman rilis** untuk unduh manual.

## Hotkey bawaan

| Hotkey | Fungsi |
| --- | --- |
| `Ctrl+Alt+A` | Screenshot layar penuh dan minta jawaban AI |
| `Ctrl+Alt+S` | Pilih area layar, lalu minta jawaban AI |
| `Ctrl+Alt+C` | Buka converter file |
| `Ctrl+Alt+R` | Buka Tulis ulang (teks di clipboard otomatis dimasukkan) |
| `Ctrl+Alt+W` | Nyalakan / hentikan **auto scan** (pindai layar tiap kali berhenti menggulir) |
| `Ctrl+Alt+T` | Buka **Chat** (kirim pertanyaan + file) |
| `Ctrl+Alt+H` | Tampilkan / sembunyikan jendela |
| `Ctrl+Alt+M` | Ganti mode (Direct → Jelaskan → Terjemah) |
| `Ctrl+Alt+Q` | Keluar |

Semua hotkey bisa diubah di **Pengaturan (⚙)**.

## Privasi dan keamanan

- **Setiap kali kamu menekan hotkey, screenshot (layar utama penuh atau area yang kamu pilih) dikirim ke penyedia AI yang kamu pilih** (bawaan: Google Gemini). Pertanyaan lanjutan memakai konteks screenshot yang sama. Jangan gunakan saat ada informasi sensitif di layar (kata sandi, data pribadi, dokumen rahasia).
- **Screenshot tidak pernah disimpan ke penyimpanan.** Gambar layar hanya ada di memori selama diproses lalu dilepas; tidak ada file gambar sementara di disk. Yang tersimpan di `%APPDATA%\FloatingAI\` hanya `config.json`, `app.log`, **`history.jsonl`** (teks jawaban, tanpa gambar), dan **`knowledge_index.json`** (indeks teks folder referensi) — log dibatasi 200 KB × 2 berkas dan riwayat dirotasi 600 entri / 3 MB.
- **Proteksi privasi aktif** berjalan lokal: zona terlarang ditutup di memori sebelum screenshot dikirim, dan teks sensitif disensor lebih dulu. Indeks referensi dibuat **tanpa** memanggil AI; hanya potongan yang benar-benar relevan yang ikut dikirim saat kamu bertanya.
- **Auto scan** memotret layar berulang kali selama sesi aktif (satu permintaan Gemini per pindai). Aktifkan hanya saat kamu memang ingin layar dibaca terus-menerus, dan hentikan dengan **Stop auto scan** atau `Esc`.
- API key disimpan sebagai **teks biasa** di `%APPDATA%\FloatingAI\config.json`. Jangan membagikan file itu, dan jangan menulis API key langsung di kode.
- Fitur **Tulis ulang** mengirim teks yang kamu masukkan ke Gemini.
- Fitur **Chat** mengirim pertanyaanmu; untuk lampiran, **isi dokumen dibaca di komputermu lalu dikirim sebagai teks**, sedangkan **gambar dan PDF dikirim apa adanya**. Jangan lampirkan dokumen rahasia bila tidak ingin isinya dibaca Gemini.
- Konversi file **lokal** tidak mengirim apa pun ke internet. Konversi **gambar** dan mode **"Pakai AI"** mengirim isi file ke penyedia AI yang kamu pilih.
- Program tidak mengirim data ke server lain selain penyedia AI (untuk jawaban) dan GitHub (untuk cek dan unduh update, bisa dimatikan di Pengaturan). Pengecekan hanya membaca informasi rilis publik; tidak ada data pribadimu yang dikirim. Bila kamu memakai Ollama lokal, tidak ada data yang keluar dari komputermu.

## Jalankan dari source

Butuh Python 3.10+ di Windows.

```bash
git clone https://github.com/altaprumah/floatingscreen-ai-test.git
cd floatingscreen-ai-test
pip install -r requirements.txt
python floating_ai.py
```

## Build `.exe` sendiri

Klik dua kali `build.bat` (atau jalankan dari terminal). Hasilnya ada di `dist\FloatingAI.exe`.

Rilis resmi dibangun otomatis oleh GitHub Actions, lihat [RELEASING.md](RELEASING.md).

## Pemecahan masalah

| Masalah | Solusi |
| --- | --- |
| Error `403 PERMISSION_DENIED` / "free tier is not available for this project" | Ini pembatasan di akun/project Google milik API key itu, bukan kerusakan program, dan bisa terjadi pada akun tertentu meski key-nya valid. Coba: (1) verifikasi usia akun Google (Info pribadi → tanggal lahir), lalu buat API key baru di [AI Studio](https://aistudio.google.com/apikey); (2) buka halaman Rate Limit di AI Studio, jika project bertanda "Free tier unavailable" akunnya perlu ditinjau Google; (3) pakai akun Google lain, atau aktifkan billing/kredit. Klik **Tes koneksi** di Pengaturan: jika tertulis "API key dikenali ✓, tetapi pemanggilan model ditolak", berarti key-nya benar dan masalahnya ada di akses free tier. |
| Penyedia tidak terdeteksi / "Penyedia AI belum dikenali" | Buka Pengaturan → **Koneksi AI**, pilih penyedia manual (atau tekan **Deteksi otomatis**), lalu **Tes koneksi**. Untuk endpoint sendiri pilih **Endpoint sendiri** dan isi Base URL (mis. `http://localhost:8080/v1`). |
| Jawaban "tidak bisa membaca gambar" | Penyedia/model yang dipakai tidak mendukung gambar (mis. Groq, DeepSeek, atau model teks saja). Scan layar dan auto scan butuh model **vision** — ganti model/penyedia di Pengaturan. |
| Jawaban terasa lambat | Pilih tingkat **Standar** di Pengaturan → Koneksi AI (model bawaan sudah berpikir ringan), dan hindari model "pro"/"opus" untuk scan harian. Auto scan mode **Realtime** memantau layar terus-menerus; kalau tidak perlu, pilih **Saat menggulir** agar lebih ringan. |
| Auto scan error "tidak bisa terhubung" | Sudah diperbaiki di v3.12.0. Bila masih muncul: buka Pengaturan → Koneksi AI → **Tes koneksi**, lalu pastikan **Base URL** kosong (kecuali memakai endpoint sendiri/Ollama). |
| Error `404 NOT_FOUND` / model tidak ditemukan | Google sesekali menghentikan model lama. Ganti nama model di Pengaturan, lalu klik **Tes koneksi**. |
| Hotkey tidak bereaksi | Mungkin bentrok dengan aplikasi lain. Ubah hotkey di Pengaturan. |
| Windows SmartScreen / antivirus memberi peringatan | `.exe` belum ditandatangani digital, dan program memakai hotkey global sehingga kadang dicurigai. Bandingkan checksum SHA256 di halaman Release, atau jalankan dari source. |
| Seret & lepas file tidak bereaksi | Klik kotak converter untuk memilih file lewat dialog. Jangan jalankan program dan Explorer dengan hak akses berbeda (mis. salah satunya "Run as administrator"), karena Windows memblokir seret & lepas di antara keduanya. |
| Word/PowerPoint/Excel → PDF hasilnya sederhana | Pasang Microsoft Office atau LibreOffice (gratis); program memakainya otomatis dan hasilnya jauh lebih akurat. |
| "Gagal memeriksa update" | Penyebab paling umum: repo masih **private** (GitHub tidak mengizinkan akses tanpa login) atau belum ada rilis. Pastikan repo publik dan ada rilis berisi `FloatingAI.exe`. |
| Update gagal: "Folder program tidak bisa ditulis" | Pindahkan `FloatingAI.exe` ke folder biasa (mis. Documents), atau unduh versi baru manual dari halaman rilis. |
| Ikon tray tidak terlihat | Klik panah `^` di taskbar, atau seret ikon ke area utama. |
| Terjadi error yang tidak jelas | Lihat log di `%APPDATA%\FloatingAI\app.log`. |

Linux dan macOS belum didukung secara resmi (hotkey global dan tray bergantung pada sistem).

## Berkontribusi

Issue dan pull request sangat diterima. Untuk perubahan besar, buka issue dulu agar kita bisa diskusi. Perubahan yang terlihat pengguna dicatat di [CHANGELOG.md](CHANGELOG.md).

## Catatan penggunaan

Program ini adalah alat bantu membaca, menerjemahkan, dan memahami isi layar. Kamu bertanggung jawab atas cara memakainya. Patuhi aturan platform, sekolah, kampus, dan ujian yang kamu ikuti: banyak ujian melarang bantuan AI, dan pelanggaran integritas akademik dapat berujung sanksi. Jawaban AI bisa keliru, jadi periksa kembali sebelum dipakai. Fitur Tulis ulang (Parafrase/Humanize) ditujukan untuk memoles tulisanmu sendiri; banyak institusi mengatur penggunaan AI pada tugas, jadi ikuti aturan yang berlaku dan cantumkan bantuan AI bila diwajibkan. Penulis tidak bertanggung jawab atas penyalahgunaan program ini.

## Lisensi

[MIT](LICENSE)
