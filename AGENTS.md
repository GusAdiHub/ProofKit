# AGENTS.md — ProofKit

## Tujuan
Bangun hosted web application **pribadi (single-user)** untuk membantu satu anggota Humas menyelesaikan administrasi persyaratan media partner, sponsor, dan kegiatan sejenis dari satu Google Form. Pengguna sendiri melakukan Follow dan Like melalui remote browser; aplikasi membaca persyaratan, memeriksa status, mengambil bukti asli setelah verifikasi, lalu **mengisi identitas dan mengunggah screenshot ke Google Form secara otomatis** (fitur utama MVP) setelah pemetaan disetujui. Unduh-dan-upload manual hanya fallback bila otomasi gagal/tidak kompatibel. Bukan aplikasi desktop, bukan multi-user.

## Acuan
- `PRD.md`: kebutuhan dan batas scope.
- `ARCHITECTURE.md`: desain service, data, deployment, dan alur.
- `TASKS.md`: urutan kerja, pengujian, dan status.
- Baca dokumen sesuai tugas; jangan membuat dokumentasi tambahan yang tidak perlu. Jika ada konflik, utamakan batas keamanan dan persyaratan yang sudah dikonfirmasi; catat asumsi yang belum teruji.

## Stack tetap
- Frontend: React, TypeScript, Vite, Tailwind CSS, shadcn/ui, pnpm. Remote browser view memakai noVNC.
- Backend: Python 3.12, FastAPI, Pydantic, Playwright Python + Chromium (headed di Xvfb), SQLite (`sqlite3`), Pillow, uv.
- Remote browser: Xvfb, x11vnc, websockify (WebSocket proxy), noVNC.
- Deployment: Docker Compose dan Nginx di VM Ubuntu Server yang sudah ada di Proxmox (berbagi host dengan aplikasi Docker lain; periksa kapasitas dulu, jangan asumsikan VM baru), Cloudflare Tunnel; Cloudflare Access di production.
- Kualitas: Ruff, pytest, ESLint, Vitest.
- Tidak ada PostgreSQL, Redis, ARQ/antrian eksternal, registrasi, multi-user, admin dashboard, AI/LLM, atau cloud selain Cloudflare Tunnel/Access.

## Aturan wajib
- Follow/Like dilakukan manusia di remote browser; jangan implementasikan auto-click untuk engagement, endpoint internal, bot massal, stealth, spoofing, atau bypass CAPTCHA/2FA/challenge/pembatasan platform. Hentikan akses otomatis jika situs melarang, menolak browser, atau menampilkan challenge.
- Gunakan hanya halaman normal yang relevan dengan satu tugas aktif; deteksi read-only dengan batas waktu. Sediakan mode manual jika deteksi/akses tidak dapat dipastikan. Tidak ada scraping massal atau polling latar terus-menerus.
- Login dilakukan pengguna di halaman resmi melalui remote browser. Jangan meminta/menyimpan password, OTP, atau token mentah; nonaktifkan password manager Chromium; jangan menyalin cookie dari browser lain. Satu browser instance, satu persistent profile.
- Jangan pernah mengekspos port VNC (5900), websockify, Chromium remote debugging, atau API langsung ke host/Internet. Satu-satunya pintu masuk production adalah Cloudflare Tunnel → Nginx, dilindungi Cloudflare Access. Playwright memakai pipe, bukan port debugging.
- Screenshot hanya dari halaman nyata setelah status terverifikasi, atau jalur manual berlabel. Tidak boleh memalsukan, mengubah status visual, atau menandai status ambigu sebagai berhasil. `Requested` bukan `Following`.
- Auto-fill identitas dan auto-upload screenshot hanya ke form yang URL-nya dikonfirmasi, setelah pemetaan kolom dan daftar file disetujui pengguna; verifikasi attachment per kolom. Jika gagal/tidak kompatibel, hentikan kolom itu dan tawarkan fallback unduh + upload manual; jangan retry paksa. Login Google dilakukan pengguna di remote browser; jika Google menolak browser (`signin/rejected`) atau menampilkan challenge, jangan bypass — pakai fallback.
- Submit Google Form hanya dilakukan pengguna sendiri setelah review di remote browser; tidak ada auto-submit atau retry submit. Status submitted dicatat hanya jika halaman konfirmasi terlihat, atau ditandai pengguna pada jalur fallback. Tidak boleh menguji upload/submit pada form acara nyata tanpa izin eksplisit; gunakan form dummy milik pengguna.
- Single-user: satu form aktif, satu konteks browser, satu tugas sosial aktif. Tidak ada akun aplikasi, registrasi, atau impersonasi orang lain.
- Jangan jalankan operasi blocking di event loop FastAPI tanpa batas waktu; satu proses backend (satu worker) memiliki Playwright. Gunakan type hints, pathlib, error terstruktur, dan log tanpa rahasia/PII berlebihan.
- Data runtime (database, screenshot, profil browser, log) hanya di persistent Docker volume, tidak di image atau Git. `.venv`, `node_modules`, build, `.env`, dan rahasia tunnel wajib diabaikan Git. Jangan gunakan data pribadi nyata di fixture.

## Cara kerja agent
1. Ikuti urutan `TASKS.md`. Kerjakan satu fase; jangan membangun UI lengkap sebelum Gate 1 (browser, Google Form auto-fill/upload, remote browser, deployment Linux) diputuskan.
2. Pisahkan uji otomatis berbasis fixture dari uji live yang memerlukan tindakan manusia. Jangan menganggap selector live atau kompatibilitas Linux benar sebelum diuji.
3. Jalankan quality gate yang relevan dan laporkan perintah serta hasil nyata:
   - Backend: `uv run ruff check .`, `uv run ruff format --check .`, `uv run pytest -q`.
   - Frontend (setelah dibuat): `pnpm lint`, `pnpm test --run`, `pnpm build`.
4. Centang tugas hanya jika acceptance criteria terpenuhi. Bagian live yang belum terverifikasi ditandai BLOCKED beserta langkah uji manual. Jangan lanjut fase berikutnya jika gate belum terpenuhi.
5. UI minimalis, clean, terinspirasi macOS: tipografi jelas, spasi lega, warna netral, komponen shadcn/ui seperlunya. Hindari "AI slop": gradien ungu, emoji dekoratif, glassmorphism berlebihan, kartu bertumpuk tanpa fungsi, copy generik. Jangan menambah fitur di luar PRD tanpa persetujuan.
