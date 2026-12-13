MotionForge — META.dur Hotfix v3

PENYEBAB YANG SUDAH DIVERIFIKASI
HTML CodeAnimation yang Anda kirim memiliki:
  const LIRIK_TERKUNCI = [
    {"meta":{"dur":51.60,...}},
    ...
  ];
  const META = LIRIK_TERKUNCI[0].meta;

Parser sebelumnya mencari meta: tanpa tanda kutip sehingga tidak cocok dengan "meta":. Parser ini menerima key JSON yang dikutip dan membaca durasi 51.60.

CARA PASANG
1. Ekstrak ZIP ke folder utama MotionForge.
2. Jalankan:
   powershell -ExecutionPolicy Bypass -File .\Install-MotionForge-MetaDur-Fix-v3.ps1
3. Pastikan muncul:
   PATCH META.DUR BERHASIL DIPASANG.
4. Rebuild API:
   docker compose build --no-cache motionforge-api
   docker compose up -d motionforge-api

Penting:
- Pastikan perintah dijalankan dari folder utama MotionForge.
- Patch mengganti server/app.py dan web/app.js saja.
- Backup otomatis dibuat. Backup lama tidak dihapus.
- Wajib rebuild image API agar perubahan backend ikut aktif.
