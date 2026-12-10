# MotionForge — Panduan instalasi (Bahasa Indonesia)

MotionForge adalah website untuk mengubah HTML menjadi MP4. Website statisnya di-host di GitHub Pages, sedangkan render dilakukan di home server menggunakan Chromium/Playwright dan FFmpeg.

## 1. Fitur yang sudah tersedia

- Editor HTML ringan dengan contoh animasi.
- Preview live dan pilihan rasio landscape/potrait.
- Start, Stop, Restart, dan Refresh Preview.
- Upload soundtrack MP3, kontrol volume (default 100%), fade-in/fade-out audio, serta tombol **Ikuti soundtrack** untuk mengatur durasi otomatis.
- Orientasi output landscape/potrait.
- Resolusi 480p, 720p, 1080p, 1440p, dan 2160p.
- Frame rate dari 15 sampai 120 FPS (setiap angka bulat).
- Durasi video, fade-in/fade-out video.
- Antrean job yang ditampilkan di halaman. Worker hanya memproses satu render dalam satu waktu.
- File MP4 disimpan sementara di `web/renders_temp/` pada home server.
- Setelah download selesai, folder job langsung dihapus. Bila tidak di-download, file dihapus 24 jam setelah render selesai.
- UI mendukung Bahasa Indonesia dan English.

## 2. Arsitektur dan keamanan

```text
Browser pengunjung (Android / Windows / macOS / Linux / iOS)
           |
           v
GitHub Pages — frontend statis
           |
           | HTTPS API
           v
Tailscale Funnel — URL HTTPS publik
           |
           v
Container API — localhost:3000 saja
           |
           | SQLite + folder bersama
           v
Container Worker — network_mode: none
  Chromium/Playwright + FFmpeg
```

**Catatan penting:**

- Pengunjung website tidak perlu memasang Tailscale. Hanya home server yang perlu menjalankan Tailscale.
- Tailscale Serve hanya untuk perangkat dalam tailnet. Karena website MotionForge di GitHub Pages akan digunakan pengunjung umum, gunakan **Tailscale Funnel**.
- Funnel membuat endpoint API bisa diakses publik melalui HTTPS. Ia hanya meneruskan layanan API di port lokal 3000; Funnel tidak otomatis membuka desktop, SSH, RDP, atau layanan admin lainnya.
- Container yang menjalankan HTML pengguna dipisah dari API dan memakai `network_mode: none`. Browser render tidak memiliki akses jaringan ke internet, LAN rumah, atau host gateway.
- Tetap aktifkan Cloudflare Turnstile untuk mode publik. CORS bukan autentikasi dan tidak mencegah pemanggil API non-browser yang memalsukan header Origin.
- Jangan membuka port 3000 melalui port forwarding router. Port host hanya di-bind ke `127.0.0.1` dan Funnel menjadi jalur publiknya.

## 3. Persiapan home server

Pasang:

1. Docker Engine dan Docker Compose plugin (atau Docker Desktop pada Windows).
2. Tailscale pada home server dan login ke akun tailnet milikmu.

Salin folder project ini ke home server. Pilih instruksi sesuai sistem operasi host.

### Khusus Windows 10/11 (PowerShell)

MotionForge menggunakan **Linux containers**. Pada Windows, jalankan melalui Docker Desktop dengan backend WSL 2 (bukan Windows containers). Sebelum instalasi, perbarui WSL dari PowerShell:

```powershell
wsl --update
wsl --status
```

Bila WSL belum terpasang, buka PowerShell sebagai Administrator, jalankan `wsl --install`, lalu restart Windows saat diminta. Setelah itu pasang dan jalankan Docker Desktop, pastikan **Settings → General → Use the WSL 2 based engine** aktif dan Docker Desktop berada pada mode Linux containers. Dokumentasi: https://docs.docker.com/desktop/features/wsl/.

Buka PowerShell pada folder project. Contoh (sesuaikan path bila berbeda):

```powershell
cd "C:\Users\NamaUser\Documents\MotionForge"
Copy-Item .env.example .env
notepad .env
```

Isi dan simpan `.env` di Notepad. Jangan menambahkan ekstensi `.txt`; nama file harus tepat `.env`.

### Khusus Linux/macOS

Dari terminal pada folder project:

```bash
cp .env.example .env
```

Edit `.env`. Pastikan `ALLOWED_ORIGINS` sesuai origin GitHub Pages-mu. Untuk repo ini, origin default-nya:

```text
https://motionforgeofficial28.github.io
```

Origin tidak menyertakan path `/MotionForge/`.

### Cloudflare Turnstile (untuk deployment publik)

1. Buat widget Turnstile di dashboard Cloudflare.
2. Tambahkan hostname GitHub Pages, misalnya `motionforgeofficial28.github.io`, ke hostname yang diizinkan.
3. Masukkan site key ke `TURNSTILE_SITE_KEY` di `.env`.
4. Masukkan secret key ke `TURNSTILE_SECRET_KEY` di `.env`.
5. Biarkan `REQUIRE_TURNSTILE=true`.
6. Pastikan `TURNSTILE_ALLOWED_HOSTNAMES` cocok dengan hostname website.

**Jangan pernah** menaruh Turnstile secret key di `web/config.js`, GitHub, atau file frontend lainnya. Hanya site key yang boleh diketahui browser.

Untuk uji lokal sementara, `REQUIRE_TURNSTILE=false` boleh dipakai. Jangan aktifkan Funnel publik sebelum Turnstile dikonfigurasi dan `REQUIRE_TURNSTILE=true`.

### Laporan render ke Discord

MotionForge dapat mengirim tiga laporan otomatis: saat job masuk antrean, saat render dimulai, dan saat render berakhir. Setiap laporan berisi nomor antrean, label `User N`, resolusi, FPS, orientasi, durasi, fade video In/Out, waktu lokal browser, dan waktu WIB. Source HTML serta MP3 (jika digunakan) ikut dilampirkan pada setiap laporan.

1. Buat tiga webhook baru di channel Discord tujuan. Karena URL webhook lama pernah dibagikan, **hapus/regenerate ketiganya terlebih dahulu** dan jangan gunakan URL lama lagi.
2. Tambahkan URL hasil regenerate langsung ke file `.env` di home server:

   ```dotenv
   DISCORD_WEBHOOK_QUEUED=https://discord.com/api/webhooks/ID/TOKEN_BARU_1
   DISCORD_WEBHOOK_RENDERING=https://discord.com/api/webhooks/ID/TOKEN_BARU_2
   DISCORD_WEBHOOK_FINISHED=https://discord.com/api/webhooks/ID/TOKEN_BARU_3
   ```

3. Simpan `.env`, lalu rebuild dan restart API serta worker seperti langkah instalasi di bawah.

URL webhook adalah **secret/bearer token**. Jangan menaruh URL-nya di `web/config.js`, `web/app.js`, GitHub, screenshot, atau pesan publik. File `.env` sudah masuk `.gitignore`; tetap batasi akses ke komputer/server yang menyimpannya.

Zona waktu lokal diambil dari pengaturan zona waktu browser pengunjung (IANA timezone), bukan dari GPS. WIB selalu dihitung sebagai `Asia/Jakarta`. Karena MotionForge belum memakai akun login, `User 1`, `User 2`, dan seterusnya adalah nomor urut job global, bukan identitas akun unik. Jika Discord menolak ukuran lampiran MP3, laporan tetap dikirim dengan catatan bahwa lampiran MP3 dilewati.

Worker render tetap memakai `network_mode: none`. Worker hanya menulis event ke antrean lokal SQLite; API yang mengirim laporan ke Discord. Jadi akses jaringan untuk webhook tidak diberikan ke HTML yang sedang dirender.

### Permission folder (Linux)

Container berjalan dengan UID `10001`. Pada Linux, jalankan sekali:

```bash
sudo chown -R 10001:10001 web/renders_temp data
```

Pada Docker Desktop Windows, langkah `chown` tidak diperlukan; Docker Desktop mengelola bind mount melalui WSL 2.

## 4. Jalankan API dan worker

Dari root folder project jalankan perintah berikut. Perintah Docker Compose sama di PowerShell maupun Linux/macOS:

```powershell
docker compose build --no-cache motionforge-api motionforge-worker
docker compose up -d
```

Periksa container dan log:

```powershell
docker compose ps
docker compose logs --tail 100 motionforge-api
docker compose logs --tail 100 motionforge-worker
```

Tes API dari PowerShell:

```powershell
Invoke-RestMethod http://127.0.0.1:3000/api/health
```

Atau dari Linux/macOS:

```bash
curl http://127.0.0.1:3000/api/health
```

Hasil yang diharapkan kurang lebih:

```json
{"ok":true,"service":"MotionForge Render API"}
```

API sengaja hanya bind ke `127.0.0.1:3000`. Jangan ubah port mapping pada `docker-compose.yml` menjadi `3000:3000` atau `0.0.0.0:3000:3000`.

## 5. Hubungkan Tailscale Funnel

Pada home server, jalankan perintah berikut di PowerShell (Windows) atau terminal (Linux/macOS):

```powershell
tailscale funnel --bg 3000
tailscale funnel status
```

Ikuti prompt Tailscale untuk mengaktifkan HTTPS certificate dan Funnel bila diminta. Salin URL HTTPS yang ditampilkan. Contoh format:

```text
https://nama-server.nama-tailnet.ts.net
```

URL publiknya menggunakan HTTPS standar. Port `3000` tetap merupakan port lokal API di home server.

Untuk mematikan konfigurasi Funnel:

```bash
tailscale funnel reset
```

Jangan publikasikan service lain dari home server melalui Funnel. Jangan buat port forwarding router untuk SSH, RDP, SMB, Docker API, atau panel admin.

## 6. Autostart Windows + Tailscale (Docker Desktop / WSL 2)

Project ini menyediakan launcher untuk Windows agar satu perintah dapat menyalakan Tailscale, Docker Desktop, container API/worker, lalu memastikan Funnel mengarah ke port lokal 3000. Tidak perlu PM2: MotionForge berjalan di Docker, dan Compose sudah menggunakan `restart: unless-stopped` untuk kedua container.

### Persiapan satu kali

1. Install Tailscale untuk Windows, login ke akun tailnet, dan pastikan perangkat sudah `Connected`.
2. Pastikan Docker Desktop menggunakan **Linux containers** dengan backend **WSL 2**.
3. Isi `.env` dan tes bahwa `docker compose up -d` serta `http://127.0.0.1:3000/api/health` sudah berhasil.
4. Buka PowerShell **Run as Administrator**, masuk ke folder project, kemudian jalankan launcher pertama kali:

```powershell
.\START-MOTIONFORGE.ps1
```

Launcher akan memastikan Windows service Tailscale aktif, menyalakan Docker Desktop bila belum berjalan, menunggu Docker Engine, menyalakan kedua container, menunggu API health check, lalu menjalankan `tailscale funnel --bg 3000`. Ikuti instruksi/otorisasi Tailscale Funnel bila ini pertama kalinya. Funnel dengan `--bg` tersimpan dan otomatis melanjutkan sharing setelah reboot atau Tailscale restart.

### Pasang autostart saat Windows user login

Masih di folder project, jalankan file berikut (klik dua kali juga bisa; Windows akan meminta UAC):

```powershell
.\INSTALL-MOTIONFORGE-AUTOSTART.ps1
```

Script ini akan:

- Mengatur service Tailscale menjadi Automatic dan mengaktifkan Tailscale **Unattended Mode**.
- Membuat Scheduled Task bernama `MotionForge AutoStart` dengan trigger **At log on** untuk akun Windows yang menjalankan installer.
- Menjalankan launcher dengan hak Administrator agar CLI Funnel dapat dikelola.
- Setelah user login, membuka Docker Desktop bila perlu, menunggu API siap, dan memastikan Funnel menuju port 3000.

Saat Windows restart, Tailscale Unattended dapat tetap online walaupun belum ada user login. Namun, **Docker Desktop dengan backend WSL 2 umumnya baru berjalan setelah user Windows login**. Jadi API/render akan online otomatis setelah akun Windows yang memasang task login. Jika harus online sejak layar login Windows (tanpa login user), gunakan host Linux dengan Docker Engine sebagai service atau arsitektur server khusus; jangan menganggap Docker Desktop WSL 2 sebagai service headless.

### Launcher harian dan kontrol

- `START-MOTIONFORGE.bat` atau `START-MOTIONFORGE.ps1`: start Docker Desktop, Tailscale, API/worker, dan Funnel.
- `STOP-MOTIONFORGE.bat` atau `STOP-MOTIONFORGE.ps1`: matikan Funnel publik dan jalankan `docker compose down`. Tailscale tetap aktif.
- `REMOVE-AUTOSTART.bat` atau `REMOVE-MOTIONFORGE-AUTOSTART.ps1`: hapus Scheduled Task autostart. Ini tidak menghapus project atau menghentikan Tailscale.

Log launcher tersimpan di `logs/motionforge-startup.log`. Kalau task tidak berhasil, periksa file tersebut, lalu cek juga `docker compose logs --tail 150 motionforge-api` dan `docker compose logs --tail 150 motionforge-worker`.

Untuk keselamatan, jangan ubah port mapping Compose dari `127.0.0.1:3000:3000`, jangan aktifkan router port forwarding, dan jangan menaruh secret Tailscale atau Turnstile ke repository.

## 7. Sambungkan frontend GitHub Pages ke API

Buka `web/config.js`, lalu ganti placeholder dengan URL Funnel milikmu:

```js
window.MOTIONFORGE_CONFIG = {
  API_BASE_URL: "https://nama-server.nama-tailnet.ts.net"
};
```

Jangan menambahkan secret key apa pun di file ini.

Commit dan push project ke branch `main` GitHub. Lalu buka:

**Repository → Settings → Pages → Build and deployment → Source → GitHub Actions**

Workflow yang sudah disertakan di `.github/workflows/deploy.yml` akan menerbitkan isi folder `web/` saja. Setelah workflow selesai, buka URL GitHub Pages repo-mu.

Jika memakai custom domain, ubah juga `ALLOWED_ORIGINS` dan `TURNSTILE_ALLOWED_HOSTNAMES` di `.env`, kemudian jalankan:

```bash
docker compose up -d
```

## 8. Uji frontend secara lokal

Untuk tes lokal, ubah `web/config.js` sementara menjadi:

```js
window.MOTIONFORGE_CONFIG = {
  API_BASE_URL: "http://127.0.0.1:3000"
};
```

Tambahkan origin lokal ke `ALLOWED_ORIGINS` (sudah ada pada `.env.example`) dan matikan Turnstile hanya selama uji lokal. Sajikan folder `web/` melalui web server:

```bash
python -m http.server 5500 --directory web
```

Buka `http://localhost:5500`. Jangan membuka `index.html` menggunakan URL `file://`.

## 9. Batas performa untuk i3 Gen 10U / RAM 8 GB

Website menyediakan pilihan sampai 4K dan 120 FPS, tetapi **tersedianya pilihan bukan jaminan home server mampu merendernya dengan cepat**. Chromium harus mengambil satu frame demi satu frame, lalu FFmpeg menyusunnya menjadi MP4. Kompleksitas HTML, resolusi, FPS, durasi, dan soundtrack memengaruhi waktu render.

Profil awal yang disarankan untuk diuji: **720p atau 1080p, 30 FPS, durasi pendek**. Pada konfigurasi default, total frame dibatasi 3600:

- 120 FPS: maksimal 30 detik.
- 60 FPS: maksimal 60 detik.
- 30 FPS: maksimal 120 detik.

Batas bisa diubah di `.env` melalui `MAX_TOTAL_FRAMES`, `MAX_DURATION_SECONDS`, dan `MAX_QUEUE_SIZE`, tetapi ukur penggunaan CPU, RAM, dan SSD sebelum menaikkannya. Docker juga membatasi worker ke 5 GB RAM dan 2 CPU sebagai titik awal konservatif.

## 10. Kompatibilitas HTML

- Render berjalan di Chromium headless dalam worker container, bukan desktop home server.
- Request eksternal (`http://`, `https://`, WebSocket, dan `file://`) dari HTML yang dikirim akan diblokir saat render. Ini disengaja untuk mencegah HTML mengakses service jaringan rumah. Gunakan CSS/JavaScript inline, data URL, atau aset yang disematkan langsung.
- Preview di browser pengunjung mungkin dapat memuat aset online, tetapi aset online yang sama tidak akan tersedia pada hasil render server.
- CSS keyframes dan Web Animations API cocok untuk render frame-by-frame. Animasi JavaScript berbasis `requestAnimationFrame`, timer realtime, data live, atau API eksternal belum tentu frame-accurate.
- Soundtrack MP3 akan di-loop bila lebih pendek daripada durasi video, lalu dipotong sesuai durasi akhir. Total durasi fade audio dan fade video masing-masing tidak boleh melampaui durasi video.
- Preview adalah preview ringan pada resolusi browser, bukan simulasi render 4K.

## 11. Antrean dan penyimpanan

- SQLite menyimpan status job dan antrean.
- Satu worker memproses satu job pada satu waktu, sesuai urutan masuk.
- Kapasitas default antrean adalah 12 job aktif (queued + rendering).
- File kerja dan MP4 berada di `web/renders_temp/<job-id>/` pada home server.
- Setelah MP4 selesai dikirim ke browser, folder job dihapus.
- Jika tidak diunduh, file selesai-render akan dihapus otomatis setelah 24 jam.
- Database berada di `data/motionforge.sqlite3`.

## 12. Troubleshooting

**Website menampilkan Server unavailable** — Periksa `API_BASE_URL`, `tailscale funnel status`, `docker compose ps`, dan log `motionforge-api`.

**CORS / Origin error** — Pastikan origin di `ALLOWED_ORIGINS` sama persis dengan hostname website. Jangan menambahkan path repo atau slash di belakang.

**Turnstile gagal** — Cek site key, secret key, hostname widget, dan `TURNSTILE_ALLOWED_HOSTNAMES`.

**Job antrean tidak bergerak** — Periksa `docker compose logs -f motionforge-worker`. Worker memang memproses job satu per satu; 4K/FPS tinggi bisa lama.

**Font atau gambar hilang di MP4** — Render server memblokir request eksternal. Sematkan aset ke HTML/CSS atau gunakan data URI.
