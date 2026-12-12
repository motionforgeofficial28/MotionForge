# MotionForge — Local Home-Server Storage Patch

Patch ini menghapus integrasi Google Drive dan mengembalikan penyimpanan hasil render ke home server.

## Kebijakan hasil render

- MP4 disimpan lokal di `web/renders_temp/<job-id>/motionforge.mp4` pada home server.
- Masa simpan adalah 24 jam sejak render selesai.
- Selama 24 jam, file dapat diunduh berkali-kali; download pertama tidak menghapus file.
- Setelah kedaluwarsa, worker membersihkan hanya folder milik job tersebut.
- Tombol **Hapus hasil** hanya menghapus job milik token akses job yang sesuai. Tidak ada tombol/panggilan untuk mengosongkan folder render bersama.
- Job baru mendapat token akses acak yang disimpan sebagai hash di SQLite. Browser menyimpan token job tersebut di localStorage dan mengirimkannya melalui header. Token job A tidak dapat mengelola job B.
- API menolak render baru ketika ruang kosong render turun di bawah 512 MB (dapat diatur lewat `MIN_FREE_RENDER_BYTES`). Batas antrean, rate limit, Turnstile dan worker terisolasi tetap berlaku.

## Pemasangan

1. Extract ZIP ini ke folder utama proyek MotionForge, tempat `docker-compose.yml`, `Dockerfile`, `server` dan `web` berada.
2. Jika diminta, pilih **Replace** untuk installer `Apply-MotionForge-Local-Storage.ps1`.
3. Jalankan PowerShell dari folder utama proyek:

```powershell
powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-Local-Storage.ps1
```

4. Setelah installer menampilkan `Patch local storage berhasil dipasang`, validasi Compose dan build ulang:

```powershell
docker compose config --quiet
docker compose build --no-cache motionforge-api motionforge-worker
docker compose up -d
docker compose ps
```

5. Push file proyek yang berubah ke GitHub:

```powershell
git add -A server web Dockerfile docker-compose.yml
git commit -m "Use per-job local render storage with 24h retention"
git push origin main
```

## Catatan penting untuk deployment publik

- Jangan menonaktifkan Turnstile atau menghapus batas antrean/rate limit pada `.env`.
- Tidak ada sistem akun. Akses job menggunakan token rahasia unik per job yang disimpan di browser yang membuatnya. Membersihkan data situs/localStorage atau berpindah browser berarti token tersebut tidak ikut berpindah.
- Hasil render lama yang MP4 lokalnya sudah dihapus oleh integrasi Drive terdahulu tidak dapat dipulihkan oleh patch ini; job baru akan memakai home server.
- Installer membuat folder backup `backup-before-local-storage-*` dan menghapus hanya baris konfigurasi `.env` yang diawali `GOOGLE_DRIVE_`. File lain di `.env` dipertahankan.
- `secrets/google-drive` dan volume Docker lama sengaja tidak dihapus otomatis untuk menghindari penghapusan data/secret tanpa pemeriksaan. Compose yang baru tidak me-mount atau memakai keduanya.
- Jangan jalankan `docker compose down -v`; perintah tersebut menghapus semua named volume proyek.

## Pemeriksaan yang dilakukan saat membuat patch

- `server/app.py`: Python compile check.
- `web/app.js` dan `web/studio.js`: Node syntax check.
- `docker-compose.yml`: YAML parse check.
- Uji API lokal: token akses per job, penolakan token user lain, download dua kali, hapus hasil per job, dan cleanup kedaluwarsa terisolasi.

Installer PowerShell disiapkan untuk Windows tetapi tidak dijalankan pada komputer Windows milik pengguna; lakukan langkah pemasangan dan `docker compose config --quiet` di home server.
