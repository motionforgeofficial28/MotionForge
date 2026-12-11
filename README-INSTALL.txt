MOTIONFORGE — PANEL LAYOUT PATCH
================================

Patch ini merapikan posisi panel dashboard tanpa mengubah logika render.

HASIL TAMPILAN
--------------
1. Editor HTML, Preview, dan Render Settings tetap menjadi workspace utama.
2. Panel Live Render Monitor dipindah ke area operasi dengan lebar penuh.
3. Advanced Render Queue dan Render History & Error Logs ditampilkan berdampingan.
4. Panel otomatis tersusun satu kolom pada layar kecil.
5. Semua ID elemen dan event handler yang dipakai app.js / studio.js tetap dipertahankan.

CARA MEMASANG
-------------
1. Extract seluruh isi ZIP ke folder utama MotionForge, yaitu folder yang berisi folder web.
2. Buka PowerShell pada folder utama MotionForge.
3. Jalankan:

   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-Panel-Layout.ps1

4. Script akan membuat backup web/index.html di folder backups\ui-layout-<timestamp>.
5. Script memasang link stylesheet baru dan memindahkan panel monitor, antrean,
   riwayat, serta notice ke bagian Render Operations.
6. File web/panel-layout.css akan digunakan sebagai stylesheet tambahan.

DEPLOY
------
Patch ini hanya mengubah frontend. Tidak perlu rebuild Docker API atau Worker.
Setelah dipasang, commit/push dua file berikut ke GitHub agar GitHub Pages diperbarui:

- web/index.html
- web/panel-layout.css (file baru)

Kemudian refresh website dengan hard refresh (Ctrl + F5).

KEAMANAN
--------
Script membuat backup sebelum menulis index.html. Script berhenti tanpa menulis
perubahan bila penanda struktur HTML yang diharapkan tidak ditemukan. Database,
.env, credentials Google Drive, secrets, data render, dan Docker volumes tidak disentuh.
