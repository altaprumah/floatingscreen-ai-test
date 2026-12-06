# Cara merilis versi baru (untuk maintainer)

1. Ubah kode, lalu naikkan `__version__` di `floating_ai.py` (mis. `"2.5.0"` → `"2.6.0"`).
2. Tambahkan entri di `CHANGELOG.md` dengan format yang **persis**:

   ```markdown
   ## [2.6.0] - 2026-12-20
   ### Ditambahkan
   - butir perubahan
   ```

   Entri ini dipakai tiga tempat: halaman rilis GitHub, jendela pembaruan di program, dan changelog yang
   terbuka otomatis setelah pengguna update. Tanpa entri, build **sengaja gagal**.
3. Commit dan beri tag yang **sama persis** dengan versi (awalan `v`):

   ```bash
   git add .
   git commit -m "Rilis v2.6.0"
   git tag v2.6.0
   git push origin main
   git push origin v2.6.0
   ```

4. GitHub Actions otomatis memeriksa kecocokan tag, membangun `FloatingAI.exe`, membuat checksum, dan
   memasang keduanya di **Releases** dengan catatan dari `CHANGELOG.md`.
5. Pengguna yang membuka program akan melihat jendela pembaruan dan bisa langsung **Perbarui sekarang**.

Penomoran: `MAJOR.MINOR.PATCH`. Perbaikan bug = PATCH, fitur baru = MINOR, perubahan yang merusak = MAJOR.

## Penting: repo harus publik agar pembaruan otomatis jalan

Program membaca rilis lewat GitHub API tanpa login, yang hanya bisa untuk repo **publik**. Pada repo private,
cek update gagal (404) dan pengguna tidak bisa mengunduh. **Jangan** menanam token GitHub di dalam program:
siapa pun bisa mengekstraknya dari `.exe`. Pilihan:

- Jadikan repo publik (kode sumbernya ikut terlihat), atau
- Simpan kode di repo private dan unggah **hanya `FloatingAI.exe` + checksum + catatan** ke repo publik terpisah
  (mis. `floating-ai-releases`), lalu arahkan `GITHUB_REPO` di `floating_ai.py` ke repo publik itu.

## Jika tag salah

```bash
git tag -d v2.6.0 && git push origin :refs/tags/v2.6.0
```

lalu perbaiki dan buat tag lagi.
