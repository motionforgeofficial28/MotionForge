MOTIONFORGE — CODEANIMATION V4 SUPPORT PATCH (FIX 2)

Catatan Fix 2: installer memperbaiki pola regex .NET untuk nama variabel underscore; tidak ada perubahan pada prompt atau nilai STYLE.

Patch ini menyesuaikan MotionForge dengan prompt MotionForge CodeAnimation v4 — Edisi Clear.
Tujuan: mempertahankan HTML/style aslinya, sambil membuat environment preview dan MP4 dapat menjalankan runtime yang diminta prompt.

YANG DIUBAH
- Preview mengizinkan hanya paket Three.js 0.160.0 pada path CDN jsDelivr yang dipatok, plus Google Fonts yang dipakai JetBrains Mono.
- Renderer mendukung enam impor statis jsDelivr +esm dari prompt. Saat MP4 dibuat, impor tersebut diarahkan ke paket npm Three.js 0.160.0 lokal, lalu import map internal ditambahkan hanya pada salinan HTML dalam memori renderer. File HTML asli tidak diubah.
- Semua modul addon dan dependensi relatif Three.js 0.160.0 tersedia lokal di image Docker.
- Cascadia Code dan JetBrains Mono dipasang di image render; sesuai prompt, Cascadia dipilih bila tersedia dan JetBrains menjadi fallback.
- HTML CodeAnimation dikenali dari kerangka window.MF, buildCameraX(), MF.H.renderFrame(), serta META.dur.
- Untuk dokumen tersebut, render otomatis memakai Portrait 1080x1920, 60 FPS, durasi META.dur, tanpa MP3 tambahan, dan tanpa fade tambahan dari pengaturan UI.
- Quick Preview ditolak untuk dokumen CodeAnimation agar tidak mengubah resolusi/FPS/gaya.
- Jam requestAnimationFrame dan performance.now disimulasikan per frame ketika MP4 di-render. Dengan begitu renderFrame mengikuti t = frame/60, bukan kecepatan screenshot komputer.
- Jika mesin animasi berpindah tier saat worker lambat, renderer menunggu proses degrade selesai sebelum melanjutkan frame berikutnya agar frame tidak terlewat.
- Kontrol Preview Start/Stop dapat mengendalikan loop window.MF.
- Worker tetap network_mode:none. CDN hanya diakses pada saat browser pengunjung memakai Preview; render MP4 memakai aset lokal di dalam image.

INSTALASI
1. Extract seluruh ZIP ke folder utama MotionForge.
2. Jalankan PowerShell dari folder tersebut:
   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-CodeAnimation-v4.ps1
3. Pastikan muncul:
   Patch CodeAnimation v4 berhasil dipasang.
4. Validasi dan rebuild image (wajib karena Dockerfile berubah):
   docker compose config --quiet
   docker compose build --no-cache motionforge-api motionforge-worker
   docker compose up -d
   docker compose ps
5. Commit dan push:
   git add Dockerfile server/app.py server/renderer.py web/app.js web/studio.js
   git commit -m "Support MotionForge CodeAnimation v4 rendering"
   git push origin main
6. Setelah GitHub Pages selesai deploy, lakukan Ctrl+F5 pada website.

PENGGUNAAN
- Tempel HTML hasil Tahap 3 prompt CodeAnimation v4 ke editor.
- Tekan Start preview untuk memutar dan Stop untuk menjeda.
- Tekan Render MP4 untuk hasil penuh. Sistem membaca META.dur dan menerapkan 1080x1920 @ 60 FPS secara otomatis.
- HTML Clear memang video bisu. MP3 yang mungkin terpilih pada panel soundtrack tidak disertakan pada format ini.

KEAMANAN & BATASAN
- Worker tidak mendapat akses internet saat menjalankan HTML pengguna.
- Paket Three.js dipatok ke 0.160.0 dan diverifikasi menggunakan SHA-512 saat Docker image dibangun.
- Request eksternal selain modul Three.js 0.160.0 yang dipatok dan stylesheet JetBrains Mono lokal tetap diblokir pada renderer.
- Cascadia Code dan JetBrains Mono dipasang lokal di image render. Google Fonts stylesheet JetBrains Mono dipenuhi dari font lokal karena worker offline. Preview browser tetap mengikuti aturan font pada HTML; bila browser tidak memiliki Cascadia Code, preview akan memakai JetBrains Mono.
- WebGL2 / SwiftShader bergantung pada dukungan Chromium dan kemampuan image host. Bila WebGL2 tidak tersedia, renderer akan melaporkan error dari boot CodeAnimation, bukan menghasilkan MP4 kosong diam-diam.
- Installer membuat backup-before-codeanimation-v4-<timestamp>. Jangan hapus sampai preview dan MP4 sudah diuji.
- Jangan menjalankan docker compose down -v.

CATATAN
Installer dibuat untuk struktur MotionForge saat ini. Jika salah satu anchor tidak cocok, pemasangan dibatalkan dan file dipulihkan dari backup; jangan menghapus folder backup.
