# ProofKit — PoC Remote Browser (Gate 1)

Web app pribadi (single-user) untuk administrasi bukti persyaratan Google Form. Versi ini **hanya proof of concept remote browser** untuk Gate 1 (T06/T07/T07a di `TASKS.md`): Chromium di server yang Anda kendalikan dari browser lewat noVNC, plus halaman uji untuk cek status Follow/Like secara read-only dan menyimpan screenshot setelah terverifikasi. Auto-fill/auto-upload Google Form belum ada (fitur utama MVP, menunggu hasil Gate 1).

Acuan: `PRD.md`, `ARCHITECTURE.md`, `TASKS.md`, `AGENTS.md`.

> Status: PoC remote browser berjalan di VM lewat SSH. Login Google ditolak dan login Instagram tertahan di reCAPTCHA. Untuk Instagram, gunakan bukti manual dari tab lokal.

## Uji ekstensi Brave dengan form dummy

1. Perbarui backend dan Nginx di VM dengan `docker compose up -d --build`. Pertahankan tunnel SSH ke `127.0.0.1:8086`. Di Mac buka `brave://extensions`, aktifkan Developer mode, pilih **Load unpacked** dan pilih folder `extension/` dari repo. Sematkan ikon ProofKit.
2. Di halaman responden form dummy milik sendiri, klik ikon ProofKit. Ekstensi membaca pertanyaan yang terlihat di bagian itu. Periksa URL form, isi nilai percobaan, koreksi URL target dan jumlah bukti (1–10 per kolom). Pakai satu panel sampai selesai. Menutup atau memuat ulang panel menghapus rencana dan pratinjau lokal.
3. Untuk Like, masukkan satu URL profil untuk memakai urutan grid, termasuk postingan yang disematkan. Untuk postingan tertentu atau instruksi terbaru atau urutan tanggal, masukkan URL postingan yang tepat satu per baris. Periksa jumlah bukti dan urutan situs yang ditampilkan lalu pilih **Setujui target dan mulai**. Situs dikerjakan sesuai kemunculan pertama. Urutan URL dan grid di tiap situs tetap sama. Jika jumlah tautan yang terbaca kurang, masukkan URL postingan yang benar satu per baris dan mulai lagi. ProofKit membuka halaman penyimpanan VM dan satu tab sosial. Saat ikon menampilkan **Izin**, klik ProofKit di toolbar tab target dan pilih **Lanjutkan** dalam 60 detik. Jika panel melaporkan popup tidak tersedia, klik ikon saja. Selama satu antrean berjalan, izin dipakai ulang di situs yang sama. Pindah dari Instagram ke TikTok memerlukan izin situs berikutnya. Jika Brave mencabut izin atau tab ditutup, periksa status panel. Biarkan tab target aktif. Follow dan Like dilakukan sendiri. Jika status positif stabil dan terlihat, ekstensi mengambil PNG dan menyimpannya ke ProofKit lewat SSH. Periksa setiap pratinjau sebelum melanjutkan.
4. Saat muncul challenge atau login ditolak, hentikan pengujian platform itu. Jika status ambigu, gunakan jalur manual di bawah. Periksa pratinjau dan status penyimpanan per file di panel. Unduh PNG dari panel jika penyimpanan gagal. File tersimpan juga tersedia di daftar Bukti halaman utama VM.
5. Hanya pada form dummy, periksa pemetaan dan centang persetujuan sebelum menjalankan pengisian sekali. Uji ini mendukung teks, radio, checkbox sederhana dan input file langsung dengan batas jelas. Saat muncul Add file, ekstensi menggunakan input file di dialog Google Picker yang dapat diakses pada docs.google.com/picker. Jika tidak ada input, ekstensi dapat memakai area seret file pada tab Upload berbahasa Inggris dengan batas jumlah dan ukuran yang cocok. Hanya satu metode dipakai per kolom. Biarkan tab form aktif. Setelah pemilihan file, tunggu hingga 30 detik untuk 1–5 lampiran atau 60 detik untuk 6–10 lampiran. Jika nama file belum terkonfirmasi, proses berhenti. Periksa dulu lampiran yang sudah muncul, lalu unduh dan unggah manual hanya yang masih kurang. Periksa setiap lampiran di form. Pengguna menentukan apakah akan mengirim.

Setelah memberi izin di tab target, kamu bisa pindah ke jendela lain sambil ProofKit mengambil bukti selama Brave masih melaporkan tab target terlihat. Biarkan tab sosial aktif di jendela asal. Jika panel menampilkan **Menunggu tab target terlihat**, kembali ke jendela target atau aktifkan tab target dalam 60 detik agar ProofKit langsung memeriksa ulang sebelum mengambil bukti. Dua jendela berdampingan membantu menjaga tab target tetap terlihat. Kembali ke jendela ProofKit jika perlu memberi izin atau melakukan Follow/Like. Jika tab target belum terbuka, baca status tepat di bawah **Setujui target dan mulai**. Jika penyimpanan tidak bisa dibuka, cek tunnel SSH dan buka `http://127.0.0.1:8086/manual.html` di Brave.

Jika upload berhenti di satu kolom, buka **Log upload** di bawah tombol pengisian dan pilih **Salin log**. Log sementara mencatat nomor kolom, tahap Picker, dan jumlah nama lampiran yang terlihat tanpa mencatat nama file, URL form, atau nilai identitas. Periksa lampiran yang sudah masuk sebelum melengkapi sisanya secara manual.

Jika dialog **Insert file** tetap kosong, tunggu sampai percobaan selesai dan periksa status kolom di panel. Untuk diagnosis saja, pastikan pratinjau sudah dicadangkan, tutup panel lama dan klik ikon ProofKit dari tab form saat dialog masih terbuka. **Cek dialog upload** menampilkan ringkasan struktur tanpa memilih atau mengunggah file. Tidak perlu menjalankan ulang pengambilan bukti.

## Bukti Instagram dari tab lokal
Dengan tunnel SSH aktif, buka `http://127.0.0.1:8086/manual.html` di browser desktop yang sama dengan tab Instagram. Pilih **Pilih tab Instagram**, bagikan hanya tab target, lalu kembali ke ProofKit. Periksa akun, status dan informasi pribadi yang terlihat. Klik **Ambil bukti** untuk menghentikan berbagi dan meninjau satu gambar. **Buang screenshot** membatalkan pengambilan. **Simpan sebagai bukti manual** mengirim PNG ke volume ProofKit (maksimal 10 MB). Pilih **Unduh** untuk melampirkannya sendiri di Google Form lokal. Pengguna memeriksa sendiri sumber dan isi gambar.

## Isi container
Satu container `proofkit` (user non-root `proofkit`, dikelola supervisord):

| Proses | Listen | Dipetakan ke host? |
|---|---|---|
| Xvfb `:99` | socket X lokal | tidak |
| Chromium (Playwright, transport pipe) | tidak ada port debugging | tidak |
| x11vnc | `127.0.0.1:5900` (dalam container) | **tidak** |
| websockify | `127.0.0.1:6080` (dalam container) | **tidak** |
| API FastAPI (uvicorn, 1 worker) | `127.0.0.1:8000` (dalam container) | tidak |
| Nginx | `:8080` | **ya, hanya `127.0.0.1:8086` di host** |

Batas resource di `compose.yaml`: RAM 2 GB (tanpa swap tambahan, termasuk `/dev/shm` 256 MB), CPU 1,5 vCPU, 512 PID. Data persisten di volume Docker `proofkit-data` → `/data`:
- `/data/browser-profile/` — profil Chromium (cookie sesi Google/IG/TikTok; **sensitif**). Password manager Chromium dinonaktifkan.
- `/data/evidence/` — screenshot.
- `/data/proofkit.db` — SQLite (dipakai mulai Fase 2).

## Prasyarat di VM
- Docker Engine + plugin Compose v2 (`docker compose version`).
- Git atau cara lain menyalin repo ke `/opt/apps/proofkit`.
- Ruang disk ±3–4 GB untuk image (Chromium + dependensi) dan data.

## Deploy manual
```sh
cd /opt/apps/proofkit            # isi repo ini
cp .env.example .env              # sesuaikan bila perlu (port default 8086)
docker compose build              # build pertama beberapa menit
docker compose up -d
docker compose ps                 # tunggu status "healthy"
docker compose logs -f proofkit   # cek log Xvfb/x11vnc/websockify/api/nginx
```

## Mengakses halaman uji
Port hanya terbuka di loopback VM. Pilih salah satu:

1. **SSH tunnel (disarankan untuk uji awal)** dari laptop:
   ```sh
   ssh -L 8086:127.0.0.1:8086 <user>@<ip-vm>
   ```
   lalu buka http://localhost:8086.
2. **Cloudflare Tunnel** ke `http://127.0.0.1:8086` (atau `http://localhost:8086` dari cloudflared di host). **Buat aplikasi Cloudflare Access (hanya email Anda) sebelum hostname diaktifkan** — siapa pun yang membuka halaman ini dapat mengendalikan akun yang login di remote browser. Validasi JWT Access di aplikasi baru dibuat di T12. Jika WebSocket VNC ditolak (403), pastikan cloudflared tidak mengubah header `Host` (`httpHostHeader` tidak diisi).

## Checklist uji Gate 1 (catat hasilnya)
**T06 — remote browser**
1. Halaman terbuka; badge kanan atas menjadi "VNC: terhubung"; layar Chromium terlihat.
2. Klik **Mulai** jika browser belum berjalan. Klik, ketik, dan scroll di layar Chromium berfungsi.
3. Buka `https://www.instagram.com/` lewat kolom **Buka halaman**; ukur kesan latensi.
4. Putuskan koneksi (refresh halaman) → klik **Sambung ulang**; Chromium tetap pada halaman yang sama.

**T07 — kompatibilitas Linux & keamanan**
1. Port host: `ss -tlnp | grep -E ':(5900|6080|8000|8080|9222)\b'` harus kosong; `ss -tlnp | grep 8086` hanya `127.0.0.1:8086`.
2. Resource: `docker stats proofkit` saat idle dan saat Instagram terbuka (catat RAM/CPU); aplikasi lain di VM tetap normal.
3. Persistensi: login Instagram di remote browser → `docker compose down && docker compose up -d` → buka Instagram lagi; harus masih login. Screenshot di daftar **Bukti** masih ada.
4. Sandbox: gunakan `PROOFKIT_CHROMIUM_SANDBOX=true` dan periksa `curl -fsS http://127.0.0.1:8086/api/browser`. Targetnya `"running":true`. Compose memakai `deploy/seccomp.json`, profil Playwright v1.66.1 dengan izin syscall `chroot` untuk sandbox zygote. Jika Chromium gagal start, catat pesan dari `docker compose logs proofkit`.
5. Test suite di Linux:
   ```sh
   docker build --target test -t proofkit:test .
   docker run --rm --shm-size=256m --cap-drop ALL \
     --security-opt no-new-privileges:true \
     --security-opt seccomp=./deploy/seccomp.json proofkit:test
   ```

**T07a — uji live di remote browser** (login selalu oleh Anda sendiri di situs resmi)
1. Instagram: login, buka profil akun yang sudah Anda follow, isi **Cek status** (Follow + URL profil) → catat status dan buka screenshot di **Bukti**. Ulangi untuk akun yang belum di-follow, akun privat yang statusnya Requested, serta post yang sudah/belum di-like.
2. TikTok: sama seperti Instagram.
3. Google: buka `https://accounts.google.com/` dan coba login sekali. Catat apakah muncul "Tidak dapat memproses login Anda" (`signin/rejected`). Jangan mencoba trik apa pun. Jika diterima, buka form dummy milik Anda dan klik **Baca form di tab form** (jangan isi/submit form acara asli).

Kirim hasil (status yang muncul vs tampilan nyata, angka `docker stats`, error) untuk dicatat di `TASKS.md`.

## Operasional
- Hentikan: `docker compose down` (data tetap di volume).
- Update: tarik perubahan repo → `docker compose build && docker compose up -d`.
- Hapus sesi login: tombol **Hapus sesi** di halaman, atau hapus seluruh data dengan `docker compose down && docker volume rm proofkit-data` (**menghapus profil, screenshot, dan database secara permanen**).
- Backup volume = backup sesi login; simpan terenkripsi.

## Pengembangan lokal (macOS)
```sh
uv sync
uv run ruff check . && uv run ruff format --check . && uv run pytest -q
PROOFKIT_DATA_DIR=/tmp/proofkit-dev uv run uvicorn proofkit.poc.app:app --port 8086
```
Di macOS tidak ada Xvfb/noVNC: Chromium tampil sebagai jendela biasa dan panel VNC menampilkan "noVNC tidak tersedia".
