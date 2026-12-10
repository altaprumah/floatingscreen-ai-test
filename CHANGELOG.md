# Changelog

Format mengikuti [Keep a Changelog](https://keepachangelog.com/id-ID/1.1.0/)
dan penomoran versi [Semantic Versioning](https://semver.org/lang/id/).

## [Belum dirilis]

## [3.24.0] - 2026-12-11
### Ditambahkan - konversi otomatis folder pengawas
- **Tunjuk satu folder, lalu lupakan.** Berkas baru (atau yang berubah) di folder itu otomatis
  dikonversi memakai alat yang dipilih, dan hasilnya disimpan di samping berkas asal.
- **Tanpa kuota:** proses memakai mesin konversi lokal (`converters.py`). Gambar dilewati supaya
  tidak memicu AI, jadi tidak ada permintaan ke Gemini.
- **Aman terhadap penyalinan setengah jadi:** berkas baru diproses setelah 2 detik tidak berubah,
  dan berkas sementara Office (`~$...`) diabaikan.
- **Tidak berulang:** daftar berkas terproses disimpan di `%APPDATA%\FloatingAI\watch_seen.json`
  (maksimal 3.000 entri), jadi berkas yang sama tidak dikonversi lagi saat program dibuka ulang.
- Pengaturan - Scan: centang **Pantau folder ini**, pilih folder, alat tujuan, dan jeda pemeriksaan.
### Catatan
- Modul baru `watchfolder.py` (murni logika) + `tests/test_watchfolder.py` (8 test).
- Total **178 test** lulus.


## [3.23.0] - 2026-12-11
### Ditambahkan - riwayat terenkripsi
- **Isi riwayat jawaban disandikan** memakai Windows DPAPI (`history.jsonl`): pertanyaan dan jawaban
  tidak lagi tersimpan sebagai teks biasa, jadi menyalin berkas ke komputer/akun lain tidak
  membocorkan isinya. Waktu, jenis, dan jumlah token tetap terbaca agar daftar riwayat tetap ringan.
- **Migrasi otomatis:** entri lama (plaintext) disandikan sekali saat program dibuka. Bila DPAPI
  tidak tersedia, program menyimpan seperti sebelumnya - tidak ada data yang hilang.
- **Bisa dimatikan** di Pengaturan - Privasi ("Enkripsi riwayat jawaban"). Entri yang tidak bisa
  dibuka (mis. setelah pindah akun Windows) ditandai jelas, bukan tampil kosong.
### Catatan
- Test baru `tests/test_store_encrypt.py` (6 test). Total **170 test** lulus.
- Belum termasuk: enkripsi transkrip rapat (.txt) - menyusul.


## [3.22.1] - 2026-12-11
### Diperbaiki
- **Scan layar di multi-monitor.** Potret hanya diambil dari monitor utama, sedangkan kotak jendela
  memakai koordinat layar virtual - jendela di monitor kedua bisa terpotong dari area yang salah.
  Sekarang crop hanya dilakukan bila sebagian besar jendela ada di monitor utama
  (`capture.mostly_inside`); selain itu otomatis memakai potret layar penuh.
- **Satu panggilan jendela aktif.** `start_ask` tidak lagi membaca jendela aktif dua kali, jadi
  keputusan crop dan kotak yang dipotong pasti dari jendela yang sama.
- **Hitungan kuota lebih akurat.** Permintaan cadangan (hedging) yang mengirim dua permintaan kini
  dihitung **2**, bukan 1 (`usage["requests"]`).
- **Config tidak lagi ditulis pada setiap jawaban.** Penyimpanan kuota ditunda 1,5 dtk dan
  digabung, sehingga auto scan / rapat tidak memicu puluhan tulis disk.
- Perintah palette "Apa yang baru" yang ternyata membuka panduan dihapus agar tidak menyesatkan.
### Catatan
- Test baru untuk `capture.mostly_inside` (4 test). Total **164 test** lulus.


## [3.22.0] - 2026-12-10
### Diubah - konsolidasi tahap 1 (kode lebih mudah dirawat)
- **Enam fungsi Windows dipindah ke `winutil.py`**: `pretty_hotkey`, `enable_dpi_awareness`,
  `set_no_capture` (kecualikan jendela dari screenshot), `apply_window_glass` (sudut membulat +
  blur/acrylic), `_hex_bgr`, dan `trim_memory`.
- Efek kaca kini membaca warna tepi langsung dari tema aktif (`theme.cur.border`), sehingga tetap
  benar ketika tema diganti - bukan dari salinan global.
- `floating_ai.py` **mengimpor ulang** nama-nama tersebut, jadi tidak ada satu pun pemanggilan
  yang berubah: perilaku identik, hanya lokasi kode yang lebih rapi.
### Catatan
- Test baru `tests/test_winutil.py` (6 test). Total **160 test** lulus.
- Tidak ada fitur baru pada rilis ini; tujuannya menyiapkan pemecahan berikutnya (panel UI,
  pengaturan, tray) supaya penambahan fitur tidak menumpuk di satu berkas 5.600 baris.


## [3.21.0] - 2026-12-10
### Ditambahkan - penjaga kuota harian
- **Hitung pemakaian per hari.** Setiap jawaban AI yang berhasil menambah penghitung
  "permintaan hari ini", dan otomatis direset saat tanggal berganti.
- **Peringatan lembut** lewat notifikasi tray saat sisa kuota tinggal sekitar 20% dan saat habis,
  plus ringkasan "Kuota hari ini: X/Y terpakai, sisa N" pada tooltip penghitung token.
- **Batas bisa diatur** di Pengaturan - AI & Model (0 = tanpa batas). Sengaja TIDAK memblokir
  fitur: angkanya perkiraan, pembatasan resmi tetap di sisi Google, jadi salah menebak tidak
  mematikan scan/chat.
### Catatan
- Modul baru `quota.py` (murni logika) + `tests/test_quota.py` (9 test). Total **154 test** lulus.
- OCR lokal (Windows.Media.Ocr) sudah dicoba, tetapi paket OCR Windows tidak tersedia di mesin
  uji sehingga fitur itu ditunda agar tidak menimbulkan regresi.


## [3.20.0] - 2026-12-10
### Ditambahkan - Command Palette (satu pintu untuk semua aksi)
- **Ctrl+Alt+K** (atau menu tray "Perintah cepat") membuka satu kotak: ketik `scan`, `pdf`,
  `rapat`, `riwayat`, `tema`, dan seterusnya. Hasil terurut (awalan diutamakan), lalu
  **Atas/Bawah + Enter** untuk menjalankan, **Esc** untuk menutup.
- Mencakup semua aksi (scan penuh/area, auto scan, chat, rapat, tulis ulang, riwayat, pengaturan,
  cek pembaruan, panduan, sembunyikan, keluar) dan seluruh 17 alat konversi. Memilih
  "Konversi: ..." langsung membuka tab Konversi dengan alat tersebut terpilih.
- Hotkey global baru dipilih **Ctrl+Alt+K** (bukan Ctrl+K) supaya tidak bentrok dengan Ctrl+K di
  VS Code dan aplikasi lain. Bisa diubah di Pengaturan - Hotkey.
### Diubah - Scan layar lebih akurat
- **Scan layar kini memotret hanya jendela aktif**, bukan seluruh layar (bisa dimatikan di
  Pengaturan - Scan). Jawaban tidak lagi ikut membaca jendela lain yang terlihat, gambar lebih
  kecil (lebih cepat & hemat kuota), dan privasi lebih terjaga.
- Bila jendela aktif tidak layak dipotret (terlalu kecil, atau jendela program sendiri), otomatis
  kembali ke potret layar penuh - tidak ada kegagalan diam-diam.
### Catatan
- Modul baru `commands.py` (katalog + pencarian, tanpa GUI) dan `capture.py` (potong jendela).
  Test baru: `tests/test_commands.py` (10) dan `tests/test_capture.py` (6).
- Total unit test kini **145**, semuanya lulus.


## [3.19.1] - 2026-12-10
### Dihapus - mode widget tepi layar (dock)
- **Mode dock dibatalkan dan dihapus seluruhnya** (`dock.py`, mixin, tesnya, kunci config
  `dock_edge`/`dock_collapse`/`dock_hidden`, serta menu tray terkait). Jendela kembali menjadi
  **jendela melayang biasa** yang digeser bebas dan tidak pernah menggulung sendiri.
- Alasan: gulung-otomatis di tepi layar terasa mengganggu (panel menyembul/menutup saat kursor
  hanya melintas di dekat scrollbar), animasi geser terasa berat pada DPI tinggi, dan perilaku
  "menutup saat kursor pergi" membuat pengguna kehilangan konteks. Akses yang bisa diandalkan
  lebih baik lewat hotkey, menu tray, dan satu kotak perintah (direncanakan).
### Catatan
- Kunci config lama otomatis diabaikan saat program dibaca, jadi tidak perlu tindakan apa pun.
- Total unit test kembali menjadi **129 test** (semua lulus).
- Fitur v3.18.0/v3.18.1 (rangkum rapat, video ke teks, PDF scan ke Word, keamanan) tetap utuh.

## [3.18.1] - 2026-12-10
### Diperbaiki — fitur rapat tidak lagi mengganggu layar
- **Jendela kecil tidak lagi muncul sendiri** setiap kali layar dipotret. Sebelumnya setiap
  potret memaksa jendela Floating AI tampil di atas rapat; sekarang panel hanya diperbarui bila
  memang sedang terbuka.
- **Mulai otomatis tidak membuka jendela** (merekam tetap berjalan di latar). Menekan tombol
  **Mulai rekam** atau menu tray tetap menampilkan panel seperti biasa.
- **Visibilitas dipulihkan dengan benar:** bila jendela sedang tersembunyi, potret tidak
  memunculkannya; bila sedang terbuka, jendela dikembalikan setelah potret selesai.
- Saat rangkuman selesai dalam keadaan jendela tersembunyi, muncul **notifikasi tray**
  "Catatan rapat tersimpan." — sebelumnya tidak ada kabar sama sekali.
### Catatan
- Semua unit test tetap lulus (**129 test**).

## [3.18.0] - 2026-12-10
### Ditambahkan — Rapat (Google Meet / Zoom) menjadi catatan
- **Tab baru "Rapat".** Selama jendela Meet/Zoom/Teams terdeteksi, layar dipotret berkala dan AI
  mengambil **hanya teks rapat** yang terlihat (caption/subtitle/slide). Baris yang sama tidak
  disimpan dua kali, jadi transkrip tidak berulang.
- **Rangkuman otomatis.** Saat rapat selesai (jendela rapat tidak terlihat selama 2 menit) atau
  saat **Rangkum sekarang** ditekan, transkrip diringkas menjadi `## Ringkasan`,
  `## Poin Penting`, `## Keputusan`, `## Tugas / Tindak Lanjut`, `## Pertanyaan Terbuka`.
- Catatan disimpan sebagai **.md** + transkrip **.txt** di `Documents\FloatingAI\Rapat` (bisa
  diganti), lengkap dengan tombol **Buka folder** dan **Salin**.
- Bisa **mulai otomatis** (Pengaturan → Scan → Rapat) dengan jeda potret, kata kunci jendela, dan
  folder yang bisa diatur. Tersedia juga di menu tray: **Rekam rapat (Meet/Zoom)**.
- Gambar rapat tetap **di memori** (tidak ditulis ke disk) dan **zona privasi** ikut diterapkan.
### Ditambahkan — Video menjadi teks
- **Video → Markdown / Teks / Word** di tab Konversi (mp4, mkv, mov, webm, avi, … juga mp3/m4a).
  Suara diambil dengan ffmpeg (mono 16 kHz), lalu AI membuat **transkrip + ringkasan**.
- Video tanpa suara (mis. rekaman presentasi) diproses dari **12 contoh gambar** yang tersebar.
- Tanpa ffmpeg/ffprobe, pesan menyebutkan cara memasangnya — tidak ada kegagalan diam-diam.
### Diubah — PDF → Word
- **Halaman hasil scan kini ikut**: halaman tanpa teks ditempel sebagai gambar, sehingga dokumen
  tetap terbaca. Halaman berteks tetap dirapikan menjadi paragraf dan daftar butir.
### Diubah — model bawaan
- Model bawaan menjadi **`gemini-3.5-flash-lite`** (paling ringan & cepat, berpikir MINIMAL).
  Kolom **Model** tetap boleh diisi manual bila ingin model lain.
### Diperbaiki — keamanan (rincian di `SECURITY.md`)
- **API key tidak lagi disimpan sebagai teks biasa**: disandikan **Windows DPAPI**. Kunci lama
  dimigrasi otomatis saat config disimpan; bila dibuka di akun Windows lain, isi ulang di Pengaturan.
- **Pembaruan otomatis** hanya menerima **HTTPS**, mencocokkan **ukuran** file rilis, dan
  **memeriksa ulang SHA-256 tepat sebelum** file dipasang.
- **Indeks referensi lokal** tidak lagi mengikuti *symlink*, sehingga tidak bisa membaca berkas di
  luar folder materi.
### Catatan
- Fitur video/rapat membutuhkan **ffmpeg + ffprobe** (mis. `winget install Gyan.FFmpeg`) dan
  API key. Setiap potret/transkripsi memakai kuota, jadi atur jeda potret sesuai kebutuhan.
- Unit test baru: `test_av.py`, `test_meeting.py`, `test_converters_tools.py`,
  `test_secret_and_update.py` — total kini **129 test**.

## [3.17.1] - 2026-12-10
### Diubah — satu model, tanpa pilihan mode
- **Pilihan Mode AI (Cepat / Seimbang / Teliti) dihapus.** Semua fitur — Tanya, Chat, auto scan,
  Tulis ulang, Konversi, Catat — kini memakai satu model: **Gemini Flash 3.6**
  (`gemini-3.6-flash`) dengan berpikir seringkas mungkin (`MINIMAL`), kombinasi tercepat dan
  paling hemat token yang terukur (0,9 dtk, 0 token "berpikir"). Tidak ada lagi setelan model
  yang bisa saling bertentangan.
- **Pengaturan → AI & Model jadi lebih sederhana:** API key, kolom **Model** (boleh kosong =
  kembali ke bawaan), satu baris keterangan model, dan sakelar permintaan cadangan.
- **`python floating_ai.py --bench`** mencetak model + tingkat berpikir (tanpa kolom mode).
### Catatan
- **Config lama dirapikan otomatis:** kunci `ai_mode` diabaikan, dan model bawaan versi
  sebelumnya dikosongkan supaya `gemini-3.6-flash` yang dipakai. Model yang Anda tulis sendiri
  tetap dihormati; kosongkan kolom **Model** bila ingin kembali ke bawaan.
- Unit test disesuaikan (uji pilihan mode diganti uji model tunggal) — total **100 test**, lulus.
- Semua perbaikan performa 3.17.0 (pool koneksi, batas waktu berlapis, permintaan cadangan,
  status hidup di tab Chat, pemangkasan riwayat) tetap berlaku.

## [3.17.0] - 2026-12-10
### Diperbaiki — jawaban terasa sangat lama / seperti menggantung
- **Penyebab utamanya bukan model, melainkan antrean di dalam program.** Dulu satu koneksi dan
  satu kunci dipakai bersama semua fitur, dan kunci itu **dipegang selama jawaban dibaca**.
  Akibatnya Chat bisa menunggu di belakang auto scan / Tanya / Tulis ulang: permintaan 3 detik
  menjadi 40 detik. Kini ada pool koneksi dan kunci hanya dipakai saat mengambil/mengembalikan
  koneksi, jadi fitur tidak lagi saling memblokir.
- **Batas waktu berlapis:** buka koneksi 5 dtk, byte pertama 15 dtk, jeda antar potongan 30 dtk,
  total 90 dtk. Server yang diam kini gagal cepat dengan pesan jelas — bukan diam sampai 1,5 menit.
- **Koneksi basi dideteksi sebelum dipakai** (diam lebih dari 45 dtk atau sudah ditutup server),
  sehingga tidak ada lagi permintaan yang hilang ke soket yang sudah mati.
- **Permintaan cadangan (hedging).** Bila byte pertama belum tiba dalam 4 dtk, salinan permintaan
  dikirim lewat koneksi kedua dan yang lebih dulu menjawab yang dipakai — ini menetralkan macet
  intermiten yang sempat terukur 40–60 dtk. Bisa dimatikan di Pengaturan → **AI & Model**
  (memakai kuota ekstra pada permintaan yang lambat).
- **Status tidak lagi diam.** Tab Chat menampilkan fase + penghitung waktu berjalan
  (`Menghubungi Gemini… · 2,4 dtk` → `Menunggu jawaban…` → `Menulis jawaban…`), jadi menunggu
  tidak terasa seperti hang. Tombol **Stop** tetap tersedia.
- **Riwayat chat tidak lagi mengirim ulang semua gambar.** Hanya 2 gambar terakhir yang ikut;
  sisanya diganti keterangan `[gambar sebelumnya]`, dan panjang riwayat dibatasi.
- **Pertanyaan lanjutan (tab Tanya) kini streaming** seperti chat, tidak lagi menunggu jawaban utuh.
- **Error 400 tidak lagi memperlambat selamanya.** Bila server menolak `thinkingConfig`, setelan
  itu dimatikan sementara lalu dicoba lagi otomatis setelah 10 menit (dulu mati sampai aplikasi
  ditutup karena klien disimpan di cache).
- **SSE kosong tidak lagi memicu permintaan kedua secara diam-diam**; alasannya dilaporkan.
### Ditambahkan
- **Mode AI: Cepat / Seimbang / Teliti** di Pengaturan → AI & Model. **Cepat** memakai
  `gemini-3.6-flash-lite` + berpikir MINIMAL; **Seimbang** (bawaan) `gemini-3.6-flash` + MINIMAL;
  **Teliti** `gemini-3.6-flash` + LOW untuk soal yang butuh analisis. Kolom Model tetap bisa diisi
  sendiri (kosong = ikut mode).
- **Catatan latency di `app.log`** untuk setiap permintaan: `connect`, `ttfb`, potongan pertama,
  total, serta jumlah token prompt/jawaban/berpikir.
- **`python floating_ai.py --bench [n]`**: 8 permintaan mini yang mencetak ttfb, median, terlama,
  dan token berpikir — alat ukur untuk membandingkan versi tanpa menebak.
- **Pesan kuota harian yang jelas.** Free tier Google dibatasi beberapa permintaan **per hari**;
  kini pesan menyebut sisa waktu tunggu, bukan sekadar "tunggu sebentar".
### Diubah
- **Berpikir dibuat seringkas mungkin (MINIMAL)** untuk mode Cepat & Seimbang. Terukur di mesin
  ini: `LOW` 3,2 dtk dengan ~100 token berpikir, `MINIMAL` 0,9 dtk tanpa token berpikir. Token
  berpikir ikut ditagih, jadi ini juga menghemat kuota.
- Token **berpikir** dihitung terpisah agar biaya terlihat jujur di footer.
- Config lama dirapikan otomatis: model bawaan dikosongkan supaya pilihan mode yang berlaku;
  model pilihan sendiri tidak diubah.
### Catatan
- Unit test baru: `tests/test_ai_transport.py`, `tests/test_ai_thinking.py`,
  `tests/test_chat_history.py` — total kini **101 test**.
- Kuota free tier Google untuk `gemini-3.6-flash` hanya **20 permintaan/hari**. Untuk pemakaian
  harian, aktifkan billing di AI Studio atau pakai mode **Cepat** (model lite punya kuota sendiri).

## [3.16.0] - 2026-12-09
### Diperbaiki — API key ditolak (400 INVALID_ARGUMENT)
- **"API key dikenali ✓, tetapi pemanggilan model ditolak" sudah tidak muncul lagi.** Penyebabnya
  program mengirim `thinkingConfig.thinkingBudget = 0`, setelan yang **tidak didukung** model Gemini 3
  ke atas (hanya menerima `thinkingLevel`) sehingga server membalas `400 INVALID_ARGUMENT` — bukan
  karena API key-nya salah. Kini yang dikirim adalah `thinkingConfig.thinkingLevel`:
  `MINIMAL` untuk model `*-lite`, `LOW` untuk model lain.
- **Cadangan otomatis.** Bila server tetap menolak setelan berpikir itu, permintaan diulang **sekali**
  tanpa setelan tersebut, jadi scan, chat, dan tes koneksi tetap berjalan apa pun model yang dipakai.
- **Pesan error 400 lebih jelas:** menyarankan mengosongkan kolom **Model** di Pengaturan lalu klik
  **Tes koneksi** (program otomatis memakai model bawaan).
### Diubah — satu tingkat saja (Standar)
- **Pilihan tingkat Hemat / Standar / Tinggi dihapus.** Sekarang hanya satu tingkat: **Standar**
  (`gemini-3.6-flash`), sehingga tidak ada lagi kombinasi tingkat + model yang ditolak server.
  Pengaturan → **AI & Model** kini berisi API key, satu baris keterangan model, dan kolom **Model**.
- **Config lama dirapikan otomatis** saat program dibuka: `tier` `hemat`/`tinggi` → `standar`, dan
  model bawaan lama (`gemini-3.5-flash-lite`, `gemini-3.5-flash`, `gemini-3.5-pro`) →
  `gemini-3.6-flash`. Model yang Anda tulis sendiri **tidak** diubah; kosongkan kolomnya bila ingin
  kembali ke bawaan.
- **Panduan (onboarding) dan Tes koneksi** memakai tingkat Standar yang sama.
### Performa — jawaban scan lebih cepat
- **Gemini tidak lagi "berpikir panjang" lebih dulu.** Bawaan model flash adalah `MEDIUM`; kini
  diturunkan ke `MINIMAL`/`LOW`, sehingga jawaban mulai mengalir jauh lebih cepat.
- **Model `gemini-3.5-flash` sudah deprecated** (otomatis dialihkan Google ke `gemini-3.6-flash`), jadi
  bawaan baru memakai `gemini-3.6-flash` agar tidak ada pengalihan tersembunyi.
- **Tes koneksi lebih ringan:** daftar model tidak lagi dibaca dua kali.
### Catatan
- Unit test baru `tests/test_ai_client.py` (12 test: satu tingkat, `thinkingLevel`, cadangan saat 400,
  dan migrasi config) — total kini **76 test**.
- Setelah memperbarui, buka Pengaturan → **AI & Model** lalu klik **Tes koneksi** sekali untuk
  memastikan koneksi sehat.

## [3.15.0] - 2026-12-09
### Diubah — tampilan baru "Obsidian Glass"
- **Tema bawaan berganti** dari Matte Indigo menjadi **Obsidian Glass**: hitam kebiruan lebih pekat dengan aksen indigo-periwinkle yang lebih lembut. Semua tema tetap lulus uji kontras WCAG (dijaga oleh unit test baru).
- **Efek kaca (glass/acrylic) di jendela:** sudut membulat, title bar gelap, dan latar semi-transparan di Windows 11; di Windows 10 otomatis memakai *blur-behind* sebagai gantinya. Bisa dimatikan lewat Pengaturan → Tampilan → **Efek kaca**.
- Jendela sedikit lebih transparan (alpha bawaan 0,94 → 0,90) agar tidak menutupi materi di belakangnya.
- **Pengaturan kini bertab** — **AI & Model**, **Hotkey**, **Scan**, **Privasi & Ref**, **Tampilan** — jadi tidak lagi berupa satu daftar panjang yang harus digulir.
- **Tombol bergaris tepi** dan **sakelar toggle modern** menggantikan checkbox abu-abu bawaan Windows; daftar pilihan (dropdown) tampil dengan sudut membulat + mode gelap.
- **Tooltip** pada tombol dan footer (penjelasan token, status privasi, fungsi tiap tombol) supaya fitur mudah ditemukan tanpa menebak.
### Ditambahkan
- **Tombol Stop untuk menghentikan jawaban AI.** Selama jawaban mengalir (tab **Tanya** maupun **Chat**) tombol **Stop** muncul dan langsung memutus permintaan, sehingga tidak perlu menunggu jawaban selesai bila salah tekan atau kuota ingin dihemat.
- **Jawaban tampil lebih rapi (Markdown):** tebal, kode inline, blok kode, dan daftar kini dirender dengan benar di area jawaban — bukan lagi tanda `**` dan `-` mentah.
- **Chat: lampirkan potongan layar** langsung dari jendela (tombol **Area**), tanpa menyimpan gambar ke disk.
- **Chat: tempel gambar dari clipboard** dengan `Ctrl+V`.
- **Chat: hapus lampiran satu per satu** (klik × pada nama file) sebelum dikirim.
- **Chat: Simpan transkrip** percakapan sebagai file `.md`.
- **Riwayat: hapus satu entri** (bukan hanya "hapus semua"), sehingga entri yang salah atau sensitif bisa dibuang tanpa kehilangan seluruh riwayat.
- **Unit test baru** `tests/test_ui_and_store.py` (kontras semua tema, tema bawaan gelap, hapus satu entri riwayat) — total kini **64 test**.
### Catatan
- Efek kaca hanya tersedia di Windows; di sistem lain jendela tetap tampil normal.
- Semua fitur versi sebelumnya (streaming, riwayat, Catat, privasi, Smart Context, referensi lokal) tetap berjalan seperti biasa.

## [3.14.0] - 2026-12-09
### Ditambahkan
- **Proteksi Privasi Aktif** (`privacy.py`, tanpa tkinter):
  - **Zona terlarang pada screenshot.** Tandai area yang selalu ditutup (mis. kolom NIK di KTP, chat pribadi, daftar nilai) memakai **Pilih zona terlarang…** di Pengaturan → Privasi. Koordinat disimpan ternormalisasi (0–1) sehingga tetap presisi saat DPI/resolusi berubah. Gaya: kotak hitam, piksel kasar, atau kabur — semuanya di memori, gambar asli tidak diubah.
  - **Sensor teks sensitif lokal.** Sebelum dikirim, email, API key/token (`AIza…`, `sk-…`, `ghp_…`, `Bearer …`, JWT), nomor telepon Indonesia/internasional, NIK/nomor kartu (13–16 digit), dan nilai setelah `password:`/`token=` diganti placeholder konsisten (`[EMAIL_1]`, `[TOKEN_1]`, …). Angka biasa (tahun, harga, hasil hitungan) **tidak** ikut tersensor.
  - **Pemulihan placeholder.** Hasil Tulis ulang dan Chat dikembalikan ke nilai asli secara lokal, jadi hasilnya tetap utuh bagi pengguna sementara data sensitif tidak pernah sampai ke server.
  - Indikator **`Privasi ✓`** di footer (beserta jumlah zona & status sensor), dan pesan `N data sensitif disamarkan` saat terjadi.
- **Smart Context (deteksi aplikasi aktif)** (`context_detect.py`, hanya `ctypes`): mengenali jendela aktif lewat Win32 (`GetForegroundWindow` + `QueryFullProcessImageNameW`) lalu mengklasifikasikannya menjadi **Kode / Spreadsheet / Dokumen / Pesan / Video / Umum**. Prompt otomatis menyesuaikan: perbaikan kode siap salin, rumus Excel siap tempel, draf balasan sopan, atau rangkuman materi. Deteksi dijalankan **paling awal** di `start_ask()` agar yang terbaca benar-benar aplikasi pengguna, dan jendela Floating AI sendiri diabaikan. Konteks juga masuk ke kunci cache jawaban.
- **Badge konteks** di status (`Konteks: Kode · Selesai · 1.8 dtk`) dan tombol **Ekstrak** di baris alat jawaban untuk menyalin hanya blok kode/rumus tanpa kalimat penjelasan.
- **Referensi Folder Lokal (basis pengetahuan pribadi)** (`knowledge.py`, tanpa dependensi baru): pilih satu folder materi; isinya dibaca lewat parser yang sudah ada (`converters.convert_local`, **tanpa memanggil AI**), dipecah menjadi potongan ~1.000 karakter dengan penanda bagian (`## Halaman N` / `## Slide N`), dan disimpan di `%APPDATA%\FloatingAI\knowledge_index.json`. Pencarian memakai **BM25 murni Python** + bonus kecocokan frasa dengan stopword ID/EN. Indeks diperbarui **inkremental** (hanya file baru/berubah, entri file yang dihapus ikut dibuang). Hasil dipakai di **Tab Chat** (dengan `Referensi: nama-file.pdf` di akhir jawaban) dan **Scan layar** (toggle cepat **Pakai referensi lokal**), dengan batas aman jumlah file/potongan agar RAM tetap ringan.
- Bagian **Privasi**, **Smart Context**, dan **Referensi Lokal** di Pengaturan, lengkap dengan status zona, progres pengindeksan (`Mengindeks 12/40 · file.pdf`), dan ringkasan indeks (`24 file · 310 bagian terindeks`).
- **Unit test** di `tests/` (61 test, `unittest` bawaan): `test_privacy.py`, `test_context_detect.py`, `test_knowledge.py`.
### Catatan
- Semua fitur baru berjalan **lokal** dan bisa dimatikan satu per satu di Pengaturan.
- Pengindeksan tidak mengirim apa pun ke internet; PDF hasil scan tanpa teks dilewati, bukan dikirim ke AI.
- Referensi lokal pada Scan layar memakai pertanyaan yang benar-benar ada (kolom tanya lanjutan / pertanyaan terakhir). Bila tidak ada teks pertanyaan, referensi dilewati agar jawaban scan tetap cepat dan tidak menyesatkan.

## [3.13.0] - 2026-12-09
### Ditambahkan
- **Jawaban muncul bertahap (streaming).** Tab **Tanya** dan **Chat** kini menampilkan jawaban kata-per-kata begitu Gemini mulai menjawab, jadi tidak ada lagi layar kosong yang menunggu. Kalau server tidak mendukung streaming, program otomatis kembali ke cara biasa.
- **Riwayat jawaban tersimpan.** Semua jawaban (scan layar, scan area, chat, tulis ulang) otomatis dicatat ke `%APPDATA%\FloatingAI\history.jsonl` sehingga bisa dibuka lagi setelah program ditutup. Tombol jam di header (atau menu tray **Riwayat jawaban…**) membuka daftar dengan **pencarian**, pratinjau, **Salin**, **Simpan .md…**, dan **Hapus semua**. Hanya teks yang disimpan — **gambar layar tidak pernah disimpan**. Bisa dimatikan di Pengaturan.
- **Tombol "Catat" (ringkasan belajar).** Dari satu entri riwayat, Gemini menyusun catatan belajar rapi (poin kunci, istilah penting, "Ingat") dan langsung menyimpannya sebagai `.md` di `Documents\FloatingAI`.
### Diubah — performa
- **Scan lebih cepat & tidak berkedip.** Jendela program kini dikecualikan dari tangkapan layar (Windows 10 2004+), jadi tidak perlu disembunyikan dan tidak perlu menunggu animasi sebelum memotret. Bila sistem tidak mendukung, cara lama tetap dipakai otomatis.
- Riwayat chat dibatasi 12 giliran dan berkas riwayat dirotasi (600 entri / 3 MB) agar pemakaian RAM dan disk tetap kecil.
### Catatan
- Riwayat bersifat lokal dan bisa dihapus kapan saja. Jangan simpan jawaban yang berisi data sensitif, atau matikan opsi **Simpan riwayat jawaban** di Pengaturan.

## [3.12.1] - 2026-12-09
### Diubah
- **Kembali ke Google Gemini saja.** Fitur "deteksi otomatis penyedia" (v3.11.0) dihapus karena banyak cacat: penyedia bisa salah tebak, `base_url` lama tertinggal, dan model tidak cocok dengan endpoint. Pengaturan → **Koneksi Gemini** sekarang hanya berisi API key, tingkat biaya, dan model — sederhana dan tidak bisa salah.
- **Model mengikuti Gemini 3.5:** Hemat `gemini-3.5-flash-lite`, Standar `gemini-3.5-flash`, Tinggi `gemini-3.5-pro`.
### Ditambahkan
- **Tab Chat (kirim file), terpisah dari scan layar.** Ketik pertanyaan dan lampirkan file: gambar, PDF, Word, PowerPoint, Excel, CSV, JSON, atau teks (maks 6 file sekali kirim, bisa seret & lepas). Percakapan bersambung (AI ingat pesan sebelumnya), Enter = kirim, Shift+Enter = baris baru, hotkey `Ctrl+Alt+T`, juga ada di menu tray. Isi dokumen dibaca di komputermu lalu dikirim sebagai teks; gambar & PDF dikirim apa adanya.
### Diperbaiki
- **Konverter "Pakai AI" (PDF/gambar → Markdown) rusak sejak v3.11.0** karena modul `Part` hilang. Sekarang berfungsi lagi.

## [3.12.0] - 2026-12-09
### Diperbaiki
- **Auto scan gagal "Tidak bisa terhubung ke penyedia AI".** Penyebabnya `base_url` yang tersimpan berisi endpoint bawaan penyedia lain, sehingga deteksi penyedia jadi salah (mis. key Gemini dipaksa lewat endpoint [OI]). Kini endpoint bawaan tidak lagi disimpan (`ai.normalize_base`), dan awalan API key diprioritaskan saat mendeteksi penyedia.
- **Koneksi mati tidak lagi jadi error.** Koneksi HTTP kini dipakai ulang (keep-alive) dan otomatis dibuka ulang + dicoba lagi bila server menutupnya. Sebelumnya satu soket basi langsung memunculkan pesan "tidak bisa terhubung".
- Pesan error koneksi kini menyebut langkah perbaikannya, bukan hanya "periksa internet dan base URL".
### Diubah — performa
- **Jawaban jauh lebih cepat.** Permintaan ke Gemini 2.5 Flash kini mengirim `thinkingConfig.thinkingBudget = 0`, sehingga model tidak "berpikir panjang" dulu (penyebab utama jawaban melambat dari ~3 detik menjadi ~10 detik). Model non-flash tidak dikirimi setelan itu agar tetap aman.
- **Payload gambar turun ~76%** (1920×1080 kualitas 90 → 1280×720 kualitas 82). Waktu encode gambar turun dari ~52 ms ke ~5 ms, dan unggahan lebih cepat.
- **Koneksi dipakai ulang** antar-permintaan: satu jabat tangan TLS tidak perlu diulang tiap scan (hemat 150–400 ms per panggilan). Klien AI juga di-cache, bukan dibuat ulang setiap scan.
- **Pemantau auto scan jauh lebih ringan.** Sidik jari layar dihitung langsung dari buffer mentah (0,13 ms untuk layar 4K) tanpa membuat objek gambar tiap frame — sebelumnya membuat gambar 4K penuh ±6 MB setiap 0,35 detik, yang membuat CPU/RAM berat dan memperlambat scan manual.
- Batas panjang jawaban per tingkat (Hemat 800 / Standar 1400 / Tinggi 2400 token) agar jawaban tidak bertele-tele dan token lebih hemat.
- Jeda kecil yang tidak perlu dikurangi (0,2 → 0,12 detik sebelum memotret).
### Ditambahkan
- **Cache jawaban layar.** Layar yang isinya sama persis tidak dikirim ulang ke AI — jawaban muncul seketika dan **0 token**. Berguna saat menggulir bolak-balik atau membuka halaman yang sama.
- **Indikator mesin AI di footer jendela:** penyedia + model aktif + token, mis. `Gemini · 2.5-flash-lite · 1.2k token`.
- Tingkat bawaan kini **Hemat** (model termurah/tercepat), dan nama model terisi otomatis bila dibiarkan kosong.

## [3.11.0] - 2026-12-09
### Ditambahkan
- **Banyak penyedia AI, bukan hanya Gemini.** Penyedia dideteksi otomatis dari bentuk API key, atau dipilih manual di Pengaturan → **Koneksi AI**: Google Gemini, [OI], Anthropic Claude, OpenRouter, Groq, DeepSeek, Mistral, xAI Grok, **Ollama (lokal, tanpa API key)**, dan endpoint sendiri yang [OI]-compatible. Modul baru `ai.py` memakai satu antarmuka untuk semuanya.
- **Tingkat biaya Hemat / Standar / Tinggi.** Setiap penyedia punya peta model sendiri, jadi satu klik cukup untuk berpindah dari model termurah ke model paling mampu. Nama model tetap bisa diubah manual.
- **Penghitung token.** Jumlah token tampil di footer jendela (sesi ini + total) dan di Pengaturan, lengkap dengan tombol **Reset**. Setelah tiap jawaban, status juga menyebut token yang dipakai.
- **Auto scan realtime.** Mode baru: layar dipantau terus-menerus, dan begitu isinya berubah (soal baru muncul) jawaban langsung dibuat — tanpa menunggu gulir dan tanpa menekan apa pun. Bisa dipilih **Realtime** atau **Saat menggulir** di Pengaturan.
### Diubah
- **Dropdown "Ubah ke" pada Konverter diganti** dari combobox polos menjadi dropdown bertema (kotak membulat, chevron, daftar dengan judul + keterangan dan sorotan). Pilihan **Gaya** dan **Bahasa hasil** di Tulis ulang memakai gaya yang sama.
- Jeda auto scan kini desimal (0,2–10 detik) sehingga mode realtime terasa instan.
- `gemini.py` digantikan oleh `ai.py` (satu implementasi untuk semua penyedia).
### Catatan
- **Aman untuk kuota:** perubahan layar digabung (debounce) dan layar yang sama tidak dipindai dua kali; area jendela program diabaikan agar jawaban yang muncul tidak memicu pindai berulang. Batas pindai per sesi tetap ada.
- Perubahan yang terjadi **saat** jawaban sedang diproses tetap dipindai setelah proses selesai, jadi soal baru tidak terlewat.
- Token yang dilaporkan berasal dari penyedia masing-masing; bila penyedia tidak mengirim info pemakaian, angka bisa tampil 0.
- Penyedia tanpa dukungan gambar (mis. Groq, DeepSeek) tidak bisa dipakai untuk Scan layar/auto scan — program memberi peringatan di Pengaturan.

## [3.10.0] - 2026-12-09
### Ditambahkan
- **Auto scan (pindai saat menggulir).** Tombol baru di tab **Tanya AI**, hotkey `Ctrl+Alt+W`, dan menu tray. Saat aktif, program memantau roda mouse: setiap kali kamu berhenti menggulir, layar dipotret lalu dijawab otomatis dan ditandai `— Pindai #n · jam —`. Sesi berhenti saat kamu menekan **Stop auto scan**, `Esc`, hotkey yang sama, atau pindah tab. Jeda setelah berhenti menggulir dan batas pindai per sesi bisa diatur di **Pengaturan → Pindai otomatis**.
### Diubah
- **Tema bawaan berganti** dari Matte Black beraksen oranye menjadi **Matte Indigo**: latar hitam kebiruan dengan aksen indigo yang lembut. Lima tema tetap tersedia dan semuanya lulus uji kontras WCAG.
### Catatan
- **Screenshot tidak pernah disimpan ke penyimpanan.** Hasil scan layar, scan area, maupun auto scan hanya berada di memori selama diproses, lalu dilepas (buffer layar ditutup segera). Tidak ada file gambar sementara di disk, jadi tidak memakan penyimpanan — cocok untuk laptop dengan ruang terbatas.
- Auto scan memakai satu permintaan Gemini per pindai. Batas bawaan 10 pindai per sesi (bisa diubah, 0 = tanpa batas) supaya kuota API tetap aman.

## [3.0.0] - 2026-12-06
### Ditambahkan
- **Panduan untuk pengguna baru**, muncul otomatis saat program pertama kali dibuka: perkenalan fitur, langkah memasang API key dari Google AI Studio (ada tombol buka AI Studio dan tes koneksi), serta cara memakai tiap tab beserta daftar hotkey. Bisa dibuka lagi lewat tombol **?** di jendela, menu tray **Panduan penggunaan…**, atau Pengaturan → **Buka panduan**.
- **Lima tema warna:** Matte Black (bawaan), Putih, Abu-abu, Ungu, dan Biru Tua, masing-masing dengan aksen yang cocok. Pilih di Pengaturan → Tampilan; tema langsung diterapkan tanpa restart. Semua tema lulus uji kontras warna (teks utama minimal 7:1).
### Diubah
- **Tata letak baru yang lebih ramah:** header ringkas (bantuan, pengaturan, tutup), tiga tab yang jelas terlihat sebagai tombol (**Tanya AI**, **Konversi**, **Tulis ulang**), tombol **Scan layar** dan **Scan area** yang besar lengkap dengan petunjuk hotkey, dan **mode jawaban berupa tombol pilihan** (Direct / Jelaskan / Terjemah) dengan penjelasan singkat, bukan lagi tulisan.
- Mode Parafrase / Humanize juga memakai tombol pilihan.
- Semua tombol memakai gaya membulat yang seragam dengan efek sorot dan tekan.
- Ukuran jendela bawaan lebih besar (460×560) agar kontrol lebih lega. Ikon bantuan, pengaturan, dan tutup digambar sendiri sehingga tampil sama di semua komputer.
### Catatan
- Tampilan berubah total, jadi ini rilis mayor. Pengaturan lamamu tetap terbawa; tema bawaan sekarang Matte Black.
- Pengguna lama yang sudah punya API key tidak akan melihat panduan otomatis; panduan bisa dibuka kapan saja.

## [2.5.0] - 2026-12-05
### Ditambahkan
- **Pembaruan otomatis** dari GitHub Releases: program memberi tahu saat ada versi baru; tombol **Perbarui sekarang** mengunduh, memverifikasi checksum SHA-256, memasang, lalu memulai ulang sendiri. Ada juga **Lewati versi ini** dan opsi **Pasang update otomatis** di Pengaturan.
- **Changelog di dalam program**: terbuka otomatis hanya sekali, saat pertama kali program berjalan setelah update. Selanjutnya bisa dilihat lewat menu tray **Apa yang baru…** atau Pengaturan → **Lihat changelog**.
- Catatan rilis di halaman GitHub Releases kini diambil dari `CHANGELOG.md`.
### Diubah
- **Performa:** klien Gemini ringan berbasis REST menggantikan library `google-genai` (RAM saat diam turun dari sekitar 76 MB ke sekitar 50 MB pada pengukuran di Linux, startup lebih cepat, ukuran `.exe` jauh lebih kecil).
- Screenshot dikirim sebagai JPEG (lebih kecil dari PNG), impor `mss` ditunda sampai dipakai, pengecekan antrean lebih jarang saat program diam, dan memori dirapikan saat jendela tersembunyi.
- Dependensi `google-genai` dihapus.

## [2.4.0] - 2026-12-04
### Ditambahkan
- **Tulis ulang teks** (tombol baru di toolbar, hotkey `Ctrl+Alt+R`, menu tray): mode **Parafrase** dan **Humanize (natural)**, gaya Standar / Formal / Santai / Ringkas, dan bahasa hasil (sama seperti teks / Indonesia / English).
- Teks panjang diproses per bagian dengan progres; hasil bisa disalin atau dijadikan teks asli untuk diolah lagi.
- Teks di clipboard otomatis dimasukkan saat panel dibuka lewat hotkey.
- Modul baru `rewrite.py` (tanpa dependensi tambahan).
### Catatan
- Rilis ini mencakup perubahan v2.3.0 (converter ala iLovePDF, pesan error free tier) yang belum sempat dirilis.

## [2.3.0] - 2026-12-04
### Ditambahkan
- **Converter ala iLovePDF:** pilihan "Ubah ke" dengan 14 alat: Ke Markdown, Ke PDF (satu per satu), Gabung jadi satu PDF, PDF → PNG/JPG/Teks/Word (teks saja), Pisah, Ambil halaman, Putar 90°/180°/270°, Kompres (seimbang/maksimal).
- Word/PowerPoint/Excel → PDF lewat Microsoft Office atau LibreOffice jika terpasang; jika tidak, versi sederhana.
- Tombol **Buka folder** untuk menampilkan file hasil; hasil tidak pernah menimpa file lama.
- Jendela otomatis membesar saat tampilan converter dibuka. Dependensi baru: reportlab, pypdfium2.
### Diperbaiki
- Error `403 PERMISSION_DENIED` "free tier is not available for this project" kini tampil sebagai pesan yang bisa ditindaklanjuti (bukan JSON mentah), begitu juga error 403 lain dan kuota gratis 0.
- **Tes koneksi** membedakan "API key tidak dikenali" dari "key dikenali tetapi pemanggilan model ditolak".
- Proses kini dipastikan berhenti setelah **Keluar**, sehingga tidak ada proses tersembunyi yang menahan kunci satu-instance.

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
