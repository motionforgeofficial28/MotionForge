MOTIONFORGE CODEANIMATION V4 — FIX 5

PERBAIKAN UTAMA
Fix 4 mengganti blok kode dengan regex yang kadang ikut memakan line ending di ujung pola. String pengganti tidak selalu mengembalikan line ending itu, sehingga baris berikutnya menempel. Fix 5 memperbaiki kedua helper penggantian (Replace-RegexOnce dan Replace-RegexAll) agar mempertahankan CRLF/LF yang memang ikut tertangkap oleh pola.

CARA PAKAI
1. Extract file ini ke folder utama proyek MotionForge (folder yang berisi Dockerfile, server/, dan web/).
2. Pastikan sebelumnya installer gagal sudah melakukan rollback. Jangan jalankan installer Fix 4 lagi.
3. Jalankan dari PowerShell:

   powershell -NoProfile -ExecutionPolicy Bypass -File .\Apply-MotionForge-CodeAnimation-v4-Fix5.ps1

4. Lanjutkan hanya bila muncul: Patch CodeAnimation v4 berhasil dipasang.

Installer membuat backup baru sebelum mengubah file dan menjalankan pemeriksaan sintaks Python. Bila pemeriksaan gagal, file target dipulihkan dari backup tersebut.

CATATAN
Fix 5 belum diuji pada mesin Windows/Docker milik pengguna. Jangan build Docker sampai installer selesai tanpa error. Jangan gunakan `docker compose down -v`. Jangan masukkan file .env, token, webhook, atau database ke ZIP yang dibagikan.
