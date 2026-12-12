MOTIONFORGE — PER-JOB RESULT CLEANUP
====================================

Apa yang berubah
----------------
- Menghapus panel UI "Google Drive temporary storage".
- Menghapus tombol Clear Waiting dan endpoint API global /api/queue/clear.
- Menambahkan tombol Hapus untuk setiap hasil render yang selesai/gagal/dibatalkan.
- Tombol "Hapus hasil saya" di Render History menghapus hanya job terminal
  yang tercatat di riwayat browser ini, satu per satu berdasarkan job ID.
- Untuk file Drive, API hanya menghapus file_id yang tercatat pada job tersebut.
  Tidak ada penghapusan folder Temporary Video Render atau penghapusan massal Drive.
- File Drive tetap dapat diunduh berulang kali sampai masa simpan 24 jam sejak
  upload berhasil berakhir. Download pertama tidak menghapus file.
- Jika penghapusan manual diminta saat ada download aktif, file tersebut ditandai
  untuk dihapus setelah transfer selesai.
- Jika upload Drive gagal, MP4 lokal dipertahankan untuk dicoba upload lagi;
  batas 24 jam baru dimulai setelah upload terverifikasi.

Catatan penting
---------------
Tombol "Hapus hasil saya" memakai daftar job ID yang disimpan di riwayat browser
ini karena aplikasi belum memiliki sistem akun/login untuk mengenali akun lintas
perangkat. Hanya ID render pada browser ini yang dikirim ke endpoint delete.
Render aktif/antrean tidak dihapus dan user lain tidak disentuh.

Cara memasang
-------------
1. Extract ZIP ini ke folder utama proyek MotionForge. ZIP akan menambahkan
   file Apply-MotionForge-Per-Job-Cleanup.ps1; file installer lama tidak perlu
   dipakai lagi.
2. Buka PowerShell dari folder utama proyek.
3. Jalankan:

   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-Per-Job-Cleanup.ps1

4. Pastikan tampil: "Patch per-job cleanup berhasil dipasang."
5. Periksa dan build ulang:

   docker compose config --quiet
   docker compose build --no-cache motionforge-api motionforge-worker
   docker compose up -d
   docker compose ps

6. Push file yang berubah:

   git add server/app.py server/google_drive.py web/app.js web/studio.js web/index.html web/panel-layout.css
   git commit -m "Scope render cleanup to individual jobs"
   git push origin main

Backup otomatis
---------------
Installer membuat folder backup-before-per-job-cleanup-* sebelum mengganti
file. Jangan hapus backup sampai fitur selesai dites.

JANGAN menjalankan docker compose down -v karena dapat menghapus volume token OAuth.
Jangan commit .env, credentials.json, Client Secret, atau token OAuth.
