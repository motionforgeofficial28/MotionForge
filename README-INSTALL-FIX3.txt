MOTIONFORGE CODEANIMATION V4 — REPAIR FIX 3

Tujuan
- Memperbaiki literal regex '\_' yang ditolak oleh .NET Regex.
- Memperbaiki baris renderer.py yang sebelumnya tergabung:
  context.route("**/*", block_network)            page = context.new_page()
- Menyisipkan perbaikan renderer tepat sebelum installer menjalankan pemeriksaan sintaks Python.

Cara pakai
1. Extract isi ZIP ini ke folder utama MotionForge, folder yang sama dengan:
   Apply-MotionForge-CodeAnimation-v4.ps1
2. Jalankan:
   powershell -NoProfile -ExecutionPolicy Bypass -File .\Repair-And-Run-MotionForge-CodeAnimation-v4-Fix3.ps1
3. Tunggu sampai installer utama menampilkan:
   Patch CodeAnimation v4 berhasil dipasang.
4. Bila berhasil, baru lanjutkan ke langkah build Docker dari README patch utama.

Keamanan
- Wrapper membuat backup installer:
  Apply-MotionForge-CodeAnimation-v4.ps1.before-fix3.bak
- Installer utama tetap memakai mekanisme backup/rollback target project-nya.
- Backup-backup sebelumnya tidak dihapus.
- Jika anchor ast.parse tidak ditemukan persis satu kali, wrapper berhenti sebelum menjalankan installer.
- Jangan hapus backup sampai CodeAnimation berhasil diuji.
