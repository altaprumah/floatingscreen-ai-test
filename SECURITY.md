# Catatan keamanan (Floating AI)

Dokumen ini merangkum **apa yang sudah diamankan**, **apa yang diperbaiki di v3.18.0**, dan
**risiko yang masih diterima**. Audit dilakukan dengan membaca kode (bukan uji penetrasi formal).

## Model ancaman

Program ini berjalan **di komputer pengguna**, memakai API key milik pengguna, dan mengirim data
ke Google Gemini hanya ketika pengguna meminta (scan, chat, konversi, rapat). Yang perlu dijaga:

1. API key tidak terbaca pihak lain di komputer yang sama.
2. File/argumen dari pengguna tidak bisa disalahgunakan menjadi perintah sistem.
3. Pembaruan otomatis tidak memasang file yang salah/berubah.
4. Data sensitif (screenshot, dokumen, rekaman) tidak tertinggal di disk tanpa diminta.

## Yang sudah aman (diperiksa)

- **Tidak ada eksekusi shell.** Semua `subprocess` memakai daftar argumen (`shell=False`); tidak ada
  `os.system`, `eval`, `exec`, atau `pickle`.
- **Konversi Office (PowerShell).** Path dikirim lewat **variabel lingkungan** (`FAI_SRC`, `FAI_OUT`),
  skripnya tetap; nama file tidak pernah disisipkan ke dalam perintah.
- **ffmpeg/ffprobe** dijalankan sebagai daftar argumen, dengan `timeout`, tanpa jendela.
- **Tidak ada `http://`.** Semua koneksi (Gemini, GitHub API, unduhan rilis) memakai HTTPS dengan
  verifikasi sertifikat bawaan Python.
- **API key tidak pernah ditulis ke log.** Yang dicatat hanya latency, jumlah token, dan status.
- **Screenshot tidak ditulis ke disk.** Ditahan di memori, ditutup setelah dipakai.
- **Zona privasi** tetap diterapkan sebelum gambar dikirim (termasuk pada fitur rapat).
- **Sensor teks sensitif** (email, token, NIK) berjalan sebelum data dikirim ke AI.

## Diperbaiki di v3.18.0

| Celah | Dampak | Perbaikan |
|---|---|---|
| API key tersimpan **plaintext** di `config.json` | Siapa pun yang bisa membaca file itu (atau menyalinnya) mendapat kunci | Disandikan **Windows DPAPI** (`CryptProtectData`, terikat akun Windows). File hanya berisi `api_key_enc`; kunci lama dimigrasi otomatis saat disimpan ulang |
| Unduhan pembaruan menerima alamat apa pun | Bila metadata rilis disalahgunakan, file bisa diunduh dari sumber lain | Hanya **HTTPS** yang diterima |
| Ukuran file rilis tidak diverifikasi | File terpotong bisa lolos bila checksum-nya kebetulan cocok (praktis tidak, tetapi murah untuk dicek) | Ukuran hasil unduhan dibandingkan dengan `size` rilis |
| Checksum diverifikasi **saat unduh**, lalu ada jeda sebelum dipasang | File bisa ditukar di antara dua langkah itu | SHA-256 **diperiksa ulang tepat sebelum** file dipasang |
| Indeks referensi lokal mengikuti **symlink** | Folder materi bisa "menarik" berkas di luar folder yang dipilih | Symlink dilewati saat pengindeksan |
| Folder sementara untuk video/rapat | Sisa rekaman bisa tertinggal | Semua proses memakai `TemporaryDirectory` yang selalu dibersihkan |

## Risiko yang masih diterima (dengan alasan)

1. **`.exe` tidak ditandatangani digital.** Pembaruan otomatis bergantung pada SHA-256 dari GitHub
   Releases. Bila akun GitHub pemilik repo diretas, penyerang bisa menerbitkan rilis berbahaya.
   Mitigasi: aktifkan 2FA di GitHub dan jangan bagikan token; verifikasi rilis secara manual bila ragu.
2. **Data dikirim ke Google** saat memakai fitur AI (gambar layar, isi dokumen, audio video/rapat).
   Itu sifat layanan; sensor teks + zona privasi hanya mengurangi, tidak menghilangkan.
3. **`config.json` tetap bisa dibaca akun Windows yang sama** (DPAPI mengikat ke akun, bukan
   melindungi dari malware yang berjalan sebagai pengguna itu).
4. **ffmpeg adalah program pihak ketiga.** Program memanggilnya sebagai alat bantu; pastikan
   diunduh dari sumber resmi (mis. `winget install Gyan.FFmpeg`).
5. **Rekaman rapat** mengandalkan teks yang terlihat di layar (caption/slide). Tidak ada perekaman
   audio diam-diam; bila caption tidak aktif, transkrip bisa kosong.

## Kebiasaan aman yang disarankan

- Aktifkan **zona terlarang** (Pengaturan → Privasi) untuk area seperti NIK, nomor kartu, atau chat pribadi.
- Jangan bagikan `FloatingAI.exe` beserta `config.json` ke orang lain.
- Periksa **halaman rilis** sebelum memasang versi baru di komputer penting.
- Matikan **permintaan cadangan** di Pengaturan bila kuota API ketat.

## Melaporkan masalah

Buka *issue* di repo GitHub proyek dengan langkah reproduksi. Jangan menyertakan API key atau isi
layar pribadi di laporan.
