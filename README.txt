MotionForge — CodeAnimation Duration & Estimate Fix (Installer v2)

FIX UNTUK INSTALLER SEBELUMNYA
Installer versi sebelumnya membutuhkan folder patch-files yang ternyata tidak tersedia pada proses ekstraksi Anda. Versi ini sudah membawa payload file di dalam installer PowerShell, jadi tidak membutuhkan folder patch-files maupun file ZIP pendamping.

CARA PASANG
1. Ekstrak seluruh isi ZIP ini ke folder utama MotionForge:
   C:\Users\...\MotionForge
2. Jalankan:
   powershell -ExecutionPolicy Bypass -File .\Install-MotionForge-Estimate-Fix.ps1
3. Pastikan muncul "Patch berhasil dipasang."
4. Rebuild dan restart API:
   docker compose build --no-cache motionforge-api
   docker compose up -d motionforge-api

Installer memeriksa ketiga file target terlebih dahulu, membuat backup bertimestamp, lalu memasang file. Jika gagal, file yang sudah sempat diubah akan dipulihkan. Backup lama tidak dihapus.

Isi patch:
- Parser META.dur frontend dan backend mendukung META dari LIRIK_TERKUNCI[0].meta.
- Estimasi waktu render dan waktu antrean ditampilkan terpisah.
- Estimasi antrean memakai data historis render jika tersedia.

Estimasi bukan jaminan 100% karena beban mesin dan kompleksitas HTML dapat berubah.
