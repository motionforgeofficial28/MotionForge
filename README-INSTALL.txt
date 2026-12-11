MOTIONFORGE — GOOGLE DRIVE TEMPORARY RETENTION (STANDALONE PATCH)
===================================================================

Paket ini memakai satu installer PowerShell mandiri. Keenam file patch
tertanam di dalam installer; TIDAK perlu folder PatchFiles.

CARA MEMASANG
-------------
1. Extract ZIP ini ke folder utama proyek MotionForge.
2. Pastikan PowerShell berada di folder utama proyek (folder yang memiliki
   docker-compose.yml / compose.yaml, serta folder server dan web).
3. Jalankan:

   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-Drive-Retention.ps1

4. Pastikan pesan “Patch Drive retention berhasil dipasang.” muncul.
   Installer otomatis membuat backup sebelum mengganti file. Jangan hapus
   folder backup-before-drive-retention-* sampai semua tes selesai.
5. Periksa dan build ulang:

   docker compose config --quiet
   docker compose build --no-cache motionforge-api motionforge-worker
   docker compose up -d
   docker compose ps

6. Commit dan push file yang berubah:

   git add server/app.py server/google_drive.py web/app.js web/studio.js web/index.html web/panel-layout.css
   git commit -m "Fix Drive temporary retention and queue downloads"
   git push origin main

FITUR DALAM PATCH
-----------------
- Folder Google Drive bernama Temporary Video Render.
- Upload MP4 lalu hapus salinan lokal setelah upload terverifikasi.
- Retensi Drive 24 jam dari waktu upload berhasil.
- Download berulang kali selama file belum kedaluwarsa.
- Clear Waiting hanya membatalkan job queued, bukan render aktif.
- Panel status dan koneksi Google Drive.

KEAMANAN
--------
- Jangan bagikan atau commit .env, credentials.json, Client Secret, atau token OAuth.
- Jangan jalankan docker compose down -v karena dapat menghapus volume token OAuth.
- Worker tetap tidak diberi akses jaringan atau token Google Drive.
- Upload OAuth dan perilaku Drive tetap harus diuji di server setelah pemasangan.
