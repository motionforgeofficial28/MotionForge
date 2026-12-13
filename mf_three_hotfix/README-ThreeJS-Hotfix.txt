MOTIONFORGE — THREE.JS PREVIEW HOTFIX

Penyebab
Patch Three.js sebelumnya menulis deklarasi CSP preview dengan tanda kutip penutup atribut HTML yang tidak di-escape di dalam string JavaScript. Akibatnya web/app.js gagal diparse browser sehingga seluruh event UI tidak terpasang (preview, render, upload MP3, dan kontrol lain ikut tidak berfungsi).

Perbaikan
- Memperbaiki hanya deklarasi CSP di web/app.js.
- Mempertahankan izin modul inti Three.js 0.160.0 pada URL CDN yang dipatok.
- Tidak mengubah renderer.py atau Dockerfile.
- Installer membuat backup otomatis dan memvalidasi app.js dengan node --check bila Node.js tersedia. Jika validasi gagal, file dipulihkan otomatis.

Pemasangan
1. Extract ZIP ke folder utama MotionForge.
2. Jalankan:
   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-ThreeJS-Hotfix.ps1
3. Pastikan muncul "Hotfix berhasil: JavaScript utama kembali valid.".
4. Commit dan push frontend:
   git add web/app.js
   git commit -m "Fix Three.js preview CSP JavaScript syntax"
   git push origin main
5. Setelah GitHub Pages ter-deploy, lakukan Ctrl+F5.

Tidak perlu rebuild Docker karena perubahan ini hanya memperbaiki JavaScript frontend. Renderer dan Dockerfile tidak diubah oleh hotfix ini.

Jika tombol kembali berfungsi tetapi Three.js masih tidak termuat di preview, periksa koneksi browser ke jsDelivr dan Console DevTools. Jangan membuka seluruh domain eksternal sebagai jalan pintas.
