MOTIONFORGE — THREE.JS CDN SUPPORT (0.160.0)

Yang diaktifkan
- Three.js 0.160.0 pada URL CDN yang diminta:
  https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js
- Preview browser dapat mengambil modul dari CDN.
- Render MP4 tidak membuka internet untuk HTML pengguna. Saat Docker build, modul diunduh ke image dan diverifikasi dengan hash SHA-384; saat render, request ke URL tersebut dipenuhi dari file lokal.
- Chromium headless diaktifkan dengan software WebGL supaya THREE.WebGLRenderer dapat digunakan.
- Worker tetap memakai network_mode: none. Request ke host lain, fetch/XHR/WebSocket, iframe, worker, dan resource eksternal lain tetap diblokir.

Cara pakai
Gunakan ES module (type="module") dengan URL yang dipatok tersebut:

<script type="module">
  import * as THREE from 'https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js';

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x101827);
  const camera = new THREE.PerspectiveCamera(55, innerWidth / innerHeight, 0.1, 100);
  camera.position.z = 4;

  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setSize(innerWidth, innerHeight);
  document.body.appendChild(renderer.domElement);

  const mesh = new THREE.Mesh(
    new THREE.IcosahedronGeometry(1, 1),
    new THREE.MeshStandardMaterial({ color: 0x9fe870, roughness: 0.35, metalness: 0.2 })
  );
  scene.add(mesh);
  scene.add(new THREE.HemisphereLight(0xffffff, 0x26334a, 2));

  function animate() {
    requestAnimationFrame(animate);
    mesh.rotation.x += 0.008;
    mesh.rotation.y += 0.012;
    renderer.render(scene, camera);
  }
  animate();
</script>

Cara pasang
1. Extract ZIP ke folder utama MotionForge.
2. Jalankan PowerShell di folder tersebut:
   powershell -ExecutionPolicy Bypass -File .\Apply-MotionForge-ThreeJS.ps1
3. Pastikan muncul pesan "Three.js 0.160.0 berhasil diaktifkan untuk preview dan render.".
4. Validasi dan build ulang kedua image:
   docker compose config --quiet
   docker compose build --no-cache motionforge-api motionforge-worker
   docker compose up -d
   docker compose ps
5. Commit dan push:
   git add Dockerfile server/renderer.py web/app.js
   git commit -m "Add isolated Three.js 0.160.0 support"
   git push origin main

Catatan penting
- Gunakan URL persis seperti di atas. Versi Three.js selain 0.160.0 belum diizinkan.
- Dukungan ini untuk modul inti three.module.js. Addons (misalnya OrbitControls), model, tekstur, font, gambar, dan resource dari host lain belum ikut diizinkan.
- Jika scene membutuhkan gambar/tekstur, sematkan sebagai data URL/Blob; permintaan jaringan eksternal selain modul inti tetap diblokir.
- Preview membutuhkan koneksi internet pada browser pengunjung untuk mengambil CDN. Worker tidak membutuhkan internet saat runtime karena modul sudah tersedia di image.
- SwiftShader adalah software rendering. Scene 3D yang kompleks dapat lebih lambat daripada GPU fisik.
- Docker build perlu koneksi internet untuk mengambil file dari CDN. Hash SHA-384 diperiksa selama build; build akan gagal jika file tidak cocok.
- Installer membuat backup otomatis untuk app.js, renderer.py, dan Dockerfile. Jangan hapus sampai preview dan hasil MP4 Three.js berhasil dites.
