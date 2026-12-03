# Cara merilis versi baru (untuk maintainer)

1. Ubah kode, lalu naikkan `__version__` di `floating_ai.py`
   (mis. `"2.0.0"` → `"2.1.0"`).
2. Tambahkan catatan perubahan di `CHANGELOG.md`.
3. Commit dan beri tag yang **sama persis** dengan versi (awalan `v`):

   ```bash
   git add .
   git commit -m "Rilis v2.1.0"
   git tag v2.1.0
   git push origin main --tags
   ```

4. GitHub Actions otomatis membangun `FloatingAI.exe`, membuat checksum, dan
   memasangnya di halaman **Releases**. Pantau di tab **Actions**.
5. Pengguna yang mengaktifkan "Cek update" akan diberi tahu saat membuka program.

Penomoran: `MAJOR.MINOR.PATCH` — perbaikan bug = PATCH, fitur baru = MINOR,
perubahan yang merusak kompatibilitas = MAJOR.

Jika build gagal karena tag tidak cocok, hapus tag lalu buat ulang:

```bash
git tag -d v2.1.0 && git push origin :refs/tags/v2.1.0
```
