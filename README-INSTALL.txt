MOTIONFORGE — PUBLIC RELEASE UPDATE
==================================

Paket ini adalah patch untuk repository MotionForge yang sudah ada (bukan salinan penuh repository).
Patch disiapkan berdasarkan struktur branch main yang diperiksa pada 9 Desember 2026.

APA YANG DIUBAH
---------------
1. Menghapus teks UI yang menyebut home server, Tailscale, alamat API, atau detail worker.
2. Menambahkan perkiraan waktu render berupa rentang menit/jam berdasarkan durasi, FPS, dan resolusi.
3. Memeriksa kesiapan engine secara berkala. Saat engine tidak siap, tombol Render dinonaktifkan dan pesan:
   "Engine render sedang off. Silakan coba lagi nanti."
   Preview HTML tetap berjalan di browser.
4. Menambahkan heartbeat worker ke SQLite. Endpoint /api/health sekarang hanya menyatakan siap bila worker masih mengirim heartbeat.
   Jika worker mati, API memberi status 503 setelah heartbeat kedaluwarsa (sekitar 8 detik).
5. Tidak mengubah API URL, Turnstile secret, konfigurasi keamanan, dan pengaturan Docker.

CARA MEMASANG
-------------
1. Buat backup folder project MotionForge terlebih dahulu.
2. Extract seluruh isi ZIP ke FOLDER UTAMA project MotionForge (folder yang berisi docker-compose.yml).
   Pilih merge/replace bila Windows menanyakan tindakan untuk folder web.
3. Buka PowerShell di folder utama MotionForge.
4. Jalankan:

   Set-ExecutionPolicy -Scope Process Bypass -Force
   .\Apply-Public-Release.ps1

5. Rebuild dan jalankan ulang container karena kode API dan worker ikut berubah:

   docker compose build --no-cache motionforge-api motionforge-worker
   docker compose up -d
   docker compose ps

6. Periksa kesiapan engine:

   Invoke-RestMethod http://127.0.0.1:3000/api/health

   Saat API dan worker sehat, hasilnya berisi:
   ok           : True
   render_ready : True

   Bila worker berhenti, endpoint akan merespons HTTP 503 dan website menonaktifkan tombol Render.

7. Push file yang berubah ke branch main agar GitHub Pages menerbitkan frontend terbaru.
   File frontend yang berubah: web/app.js, web/index.html, web/public-release.js.
   File backend yang berubah: server/app.py, server/worker.py.

UJI ENGINE OFFLINE
------------------
Untuk menguji saat worker dimatikan sementara, jalankan:

   docker compose stop motionforge-worker

Tunggu sekitar 10–15 detik, lalu refresh website. Preview tetap dapat digunakan, status menampilkan
"Engine render sedang off. Silakan coba lagi nanti.", dan tombol Render tidak aktif.

Nyalakan kembali worker:

   docker compose start motionforge-worker

Website memeriksa ulang status setiap 5 detik dan mengaktifkan Render setelah engine kembali siap.

CATATAN PENTING TENTANG PRIVASI
-------------------------------
Patch ini menghapus detail infrastruktur dari tampilan pengguna dan respons health sederhana.
Namun API_BASE_URL di web/config.js tetap dapat dilihat oleh siapa pun yang memeriksa source website
statis. Alamat endpoint publik bukan secret. Untuk menyamarkan hostname Tailscale, gunakan domain API
khusus atau reverse proxy/API gateway di depan layanan. Jangan pernah menaruh TURNSTILE_SECRET_KEY
atau credential lain di folder web atau repository.

Estimasi waktu render adalah perkiraan heuristik, bukan janji waktu selesai. Kompleksitas HTML,
asset, beban render, dan antrean dapat membuat waktu aktual berbeda.
