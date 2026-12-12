MOTIONFORGE — PUBLIC HTML SANDBOX HARDENING

Tujuan
- Mengisolasi HTML pengguna dari antarmuka utama MotionForge.
- Mencegah HTML pengguna memuat iframe/frame/object/embed, mengirim form, membuat koneksi jaringan, memakai worker/manifest, atau membuka popup/dialog/download.
- Mempertahankan dukungan script inline dan CSS inline untuk animasi, SVG, canvas, serta gambar/font/media data/blob.

Penting: elemen panel yang hanya berupa HTML/CSS (misalnya <div class="panel">) tetap boleh terlihat pada preview dan hasil MP4 sebagai konten visual. Tidak ada cara generik untuk mengetahui bahwa sebuah <div> adalah "panel berbahaya" tanpa juga memblokir desain dashboard/UI yang sah. Proteksi ini memastikan panel tersebut tidak dapat mengambil alih website MotionForge, mengakses DOM induk, menavigasi keluar dari iframe preview, atau berkomunikasi ke jaringan.

Pemasangan
1. Extract ZIP ke folder utama MotionForge.
2. Jalankan PowerShell dari folder tersebut:
   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-HTML-Sandbox.ps1
3. Pastikan muncul: Proteksi HTML MotionForge berhasil dipasang.
4. Validasi dan build:
   docker compose config --quiet
   docker compose build --no-cache motionforge-api motionforge-worker
   docker compose up -d
5. Commit dan push:
   git add server/renderer.py web/app.js
   git commit -m "Harden untrusted HTML preview and render sandbox"
   git push origin main

Backup
Installer membuat folder backup-before-html-sandbox-<timestamp>. Jangan hapus sampai preview dan render diuji.

Tes yang disarankan
- HTML animasi CSS/JS inline harus tetap tampil.
- Konten dengan iframe/iframe embed harus gagal dimuat.
- fetch/XHR/WebSocket ke alamat eksternal harus diblokir.
- Klik tautan tidak boleh meninggalkan preview.
- Popup, dialog, dan download dari HTML pengguna tidak boleh terbuka.

Batasan
- Ini memperkuat sandbox browser dan kebijakan konten, bukan jaminan mutlak terhadap seluruh kerentanan zero-day browser atau kode native.
- Panel visual tetap dapat muncul dalam video karena itu adalah konten yang sedang diminta pengguna untuk dirender.
