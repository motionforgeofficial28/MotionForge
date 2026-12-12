MOTIONFORGE — FAVICON & LANGUAGE PICKER UI PATCH

Isi patch:
- Mengganti favicon tab browser ke Logo/Favicon.png yang kamu berikan.
- Merapikan kontrol bahasa menjadi pill compact dengan ikon, label, chevron, focus state, dan ukuran responsif.
- English / Bahasa Indonesia tetap menggunakan mekanisme lama; preferensi bahasa di localStorage tidak diubah.
- Cache-busting stylesheet dan app.js agar perubahan langsung terbaca setelah deploy.

CARA MEMASANG
1. Extract ZIP ini langsung ke folder utama proyek MotionForge (folder yang berisi web/).
2. Jalankan PowerShell dari folder utama proyek:

   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-Language-UI.ps1

3. Pastikan muncul pesan:
   Patch favicon dan language picker berhasil dipasang.

4. Untuk website GitHub Pages, push file yang berubah:

   git add web/index.html web/styles.css web/app.js
   git commit -m "Polish language picker and update favicon"
   git push origin main

Tidak perlu rebuild Docker karena patch ini hanya menyentuh frontend statis.

BACKUP
Installer membuat backup otomatis di folder backup-before-language-ui-<timestamp>.
Jangan hapus backup sampai favicon dan pemilih bahasa selesai diperiksa di website publik.

CATATAN
Favicon di-load langsung dari URL raw GitHub yang diberikan. Setelah push, lakukan hard refresh browser (Ctrl+F5) bila ikon tab lama masih terlihat.
