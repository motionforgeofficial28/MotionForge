MotionForge CodeAnimation v4 — Installer Fix 4

Perbaikan dalam versi ini:
- Memperbaiki anchor regex renderer agar cocok dengan indentasi aktual 24 spasi pada page.evaluate() di dalam blok try.
- Memperbaiki isi frame-step agar if motionforge_clear menjadi isi blok try, bukan sejajar dengannya.
- Menghapus kode perbaikan Fix 3 yang sebelumnya tertanam di dalam installer utama.
- Mempertahankan mekanisme backup dan rollback installer.

Pemasangan:
1. Extract file ZIP langsung ke folder utama proyek MotionForge (folder yang memiliki Dockerfile, server, dan web).
2. Jalankan dari PowerShell:
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Apply-MotionForge-CodeAnimation-v4-Fix4.ps1
3. Pastikan muncul: Patch CodeAnimation v4 berhasil dipasang.
4. Jika gagal, installer akan mengembalikan file proyek target ke backup yang dibuat pada awal proses.

Catatan:
- Jalankan dari folder proyek utama; jangan dari subfolder.
- Jangan build Docker sebelum installer selesai dengan sukses.
- Installer, Docker build, WebGL/SwiftShader, dan hasil MP4 belum diuji di komputer pengguna.
