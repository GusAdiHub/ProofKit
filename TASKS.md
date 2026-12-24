# TASKS — ProofKit

Kerjakan berurutan. Jangan mencentang tugas karena kode saja sudah dibuat. Setiap gate membutuhkan hasil nyata; gunakan BLOCKED jika akses/izin/tampilan tidak dapat dipastikan dan tawarkan manual fallback sebelum meminta persetujuan perubahan scope.

Riwayat: 2026-12-24 Fase 1 dikerjakan sebagai aplikasi desktop. Pada hari yang sama scope berubah menjadi **hosted web application single-user** (FastAPI + React, remote browser noVNC, Docker Compose di Ubuntu/Proxmox, Cloudflare Tunnel/Access). Hasil Fase 1 dipertahankan; Gate 1 ditambah remote browser dan kompatibilitas deployment Linux.
Koreksi pengguna 2026-12-24: **auto-fill identitas dan auto-upload screenshot ke Google Form tetap fitur utama MVP**; unduh + upload manual hanya fallback. Deployment memakai VM Ubuntu yang sudah ada (berisi aplikasi Docker lain); kapasitas diperiksa dulu, VM baru tidak diasumsikan.

## Audit kode setelah perubahan scope (2026-12-24)
- Dipertahankan apa adanya (relevan untuk backend web): `automation/browser.py` (persistent context, `flock`, `run_bounded`/`CancelToken`, tab per peran, clear session, gate login/challenge/rejected), `automation/social.py`, `instagram.py`, `tiktok.py`, `evidence/capture.py`, `automation/google_forms.py` (validasi URL, `wait_for_responder`, ekstraktor), `models.py`, `settings.py` (`PROOFKIT_DATA_DIR` → `/data` di container).
- Ekstraktor `google_forms_extract.js` dipakai untuk dua jalur: halaman form live di remote browser (utama) dan HTML yang diunggah pengguna via `set_content` (fallback).
- Sementara/akan diganti: `__main__.py` (CLI spike dev; prompt `input()`, opsi `--browser chrome|brave`, path Brave khusus macOS) → diganti API FastAPI di T12; opsi Chrome/Brave dihapus saat itu karena production hanya Chromium Playwright.
- Risiko Linux yang belum diuji: `chromium_sandbox=True` di Docker (butuh non-root + seccomp/userns), headed Chromium di Xvfb, font emoji/CJK, `fcntl.flock` pada volume Docker (diharapkan aman di volume lokal ext4).
- Test: 89 test (dulu 65; +4 redirect JS/timeout login/rejected sign-in/gate rejected; +20 PoC: validasi target, `PROOFKIT_SCREEN`, API PoC, preferensi password, Origin, evidence traversal) lulus di macOS. Belum dijalankan di Linux/container.

## Fase 1 — Spike browser, remote browser, deployment (sebelum UI lengkap)
- [x] T01 Bootstrap backend `src` layout, Python 3.12 + uv, pyproject, .gitignore, Ruff, pytest; Chromium Playwright. Buat fixture lokal dan uji awal. AC: lint, format, test lulus.
  - Hasil: `.venv` (Python 3.12.16), `pyproject.toml` + `uv.lock`, Playwright 1.66.1 + Chromium. `ruff check` lulus, `ruff format --check` lulus, `pytest -q` 69 passed saat T01 (sekarang 89, lihat audit). Frontend React belum dibuat (T14).
  - Catatan: `uv sync` pertama dijalankan sebelum `src/proofkit` ada sehingga paket editable tidak terpasang; diperbaiki dengan `uv sync --reinstall-package proofkit`.
- [ ] T02 Browser manager: headed persistent context, lock, timeout/cancel, login manual, tab reuse, clear session. AC: sesi fixture bertahan restart; login asli hanya oleh pengguna; challenge/penolakan berhenti aman.
  - BLOCKED (live). Teruji di fixture: profil khusus (0700), lock `flock`, `run_bounded`/`CancelToken`, reuse tab + tutup tab transient, `clear_session`, gate login/challenge/rejected. Cookie fixture bertahan setelah restart dan hilang setelah clear session.
  - Live macOS: headed Chromium & Brave berhasil dibuka; login Google ditolak (lihat T03). Login IG/TikTok belum diuji. Headed di Xvfb Linux → T06.
- [x] T03 Periksa contoh https://forms.gle/51kCpouBeofHuAit9 secara read-only. Catat struktur aktual tanpa isi/upload/submit; jika akses gagal, minta isi dari pengguna tanpa mengarang struktur.
  - BLOCKED (perlu isi form dari pengguna). Live 2026-12-24: `forms.gle` → 200 + redirect JavaScript → `accounts.google.com` (form wajib login). Respon URL: `docs.google.com/forms/d/e/1FAIpQLSfSj5fa-ejbmFWiD4qDX2JuY3-Iq8gL_rn-a889Nq1XrYs39g/viewform`.
  - Login Google di browser otomatis DITOLAK (`/v3/signin/rejected`, "Browser atau aplikasi ini mungkin tidak aman") pada Chromium Playwright dan Brave via Playwright, diuji pengguna di macOS. Tidak ada bypass. Chrome resmi belum diuji (tidak terinstal). Safari tidak didukung Playwright.
  - Perbaikan dari uji live: `wait_for_responder` menunggu redirect JS + login manual (batas 5 menit); gate `rejected` menghentikan proses segera; sandbox Chromium diaktifkan.
  - 2026-12-24: link kedua dari pengguna `forms.gle/s1Qut4tuQiAkYxCg8` mengarah ke form yang SAMA (ID `1FAIpQLSfSj5fa-…Yrs39g`), juga wajib login; dibaca read-only headless tanpa interaksi.
  - Struktur aktual (2026-12-24, dari salinan teks halaman oleh pengguna yang login; email diganti di fixture `tests/fixtures/forms/contoh_gform_copy.txt`): judul "contoh gform"; satu halaman (tidak terlihat tombol Next); pemberitahuan nama/email/foto akun Google dicatat saat upload/submit. Kolom: (1) NAMA — teks; (2) NIM — teks; (3) JABATAN — pilihan INTI/KOOR/WK/ANGGOTA; (4) SIE — pilihan ACARA/KESEKRE/PENGDAN/HUMAS/KONSUMROH/PUBDOK/PREMAN; (5) FOLLOW IG @instiki.developer.club — upload 1 file image, maks 10 MB; (6) LIKE 5 POSTINGAN TERATAS @instiki.developer.club — upload maks 5 file image, maks 10 MB per file. Tidak ada link di form (hanya handle).
  - Ketidakpastian: jenis pilihan JABATAN/SIE (radio, checkbox, atau dropdown) dan tanda wajib (*) tidak terlihat di salinan teks; tombol Submit tidak ikut tersalin. Perlu screenshot atau HTML (Cmd+S) bila dibutuhkan. "5 postingan teratas" mengikuti aturan PRD (urutan grid termasuk pinned, dikonfirmasi pengguna).
  - Keputusan awal "otomasi Google Form tidak dipakai" DIBATALKAN oleh koreksi pengguna 2026-12-24: auto-fill/auto-upload tetap fitur utama (T05, T07a, T11a); teks/HTML dan unduh manual menjadi fallback. Fixture teks sudah dibuat; parser di T09.
- [ ] T04 Spike IG/TikTok: deteksi read-only pada halaman yang dibuka; follow/like, negative, requested, unknown, overlay, login, challenge. AC: tanpa klik engagement otomatis, screenshot valid dari viewport nyata, manual fallback untuk status tidak pasti.
  - BLOCKED (live, perlu sesi pengguna). Fixture lulus: IG follow (Following/Follow/Requested/label asing/tanpa tombol/overlay/challenge/target salah/redirect login), IG like (Unlike/Like/like komentar pengecoh/konflik), TikTok follow (Following/Friends/Follow/Requested/tanpa `data-e2e`), TikTok like (hanya `aria-pressed`). 0 klik terbukti; capture ditolak jika bukan positif, atomik + sha256 jika positif.
  - Asumsi selector belum terverifikasi: IG `header button`, like `svg[aria-label]` di section yang memuat ikon Comment; TikTok `[data-e2e="follow-button"]`, `button[aria-pressed]:has([data-e2e="like-icon"])`; label Indonesia.
  - Langkah manual (macOS, sementara sebelum T06): `uv run proofkit observe instagram follow https://www.instagram.com/<akun>/ --handle <akun> --capture`; login di jendela bila diminta lalu Enter. Ulangi untuk `like <url-post>` dan `tiktok`. Wajib diulang di remote browser Linux setelah T06 karena IP/fingerprint server dapat memicu perilaku berbeda.
- [ ] T05 Spike auto-fill + auto-upload pada Google Form dummy milik pengguna (struktur seperti form contoh: NAMA, NIM, JABATAN, SIE, upload 1 image, upload ≤5 image, ≤10 MB): login Google oleh pengguna di remote browser, baca struktur, isi identitas, lampirkan file lewat dialog upload (Google Picker/iframe), verifikasi attachment per kolom, tangani error batas file. AC: mapping disetujui, nilai dan file benar terlihat di form, error tertangani dengan fallback, submit hanya oleh pengguna.
  - BLOCKED. Prasyarat: login Google diterima di remote browser tanpa bypass (macOS: ditolak; Linux: T07a) dan form dummy dari pengguna. Fixture lokal form filler (tanpa jaringan) dapat dibuat lebih dulu bila disetujui; belum dibuat. Jika login tetap ditolak, Gate 1 meminta keputusan pengguna; fallback manual tetap tersedia.
- [ ] T06 Spike remote browser di Linux container: Xvfb + Chromium headed (Playwright, pipe) + x11vnc (`-localhost`) + websockify + klien noVNC minimal. AC: dari browser lain, pengguna dapat melihat dan mengendalikan Chromium (ketik, klik, scroll) lewat WebSocket; screenshot Playwright identik dengan yang terlihat; profil bertahan setelah restart container; tidak ada port 5900/6080/debugging di host; latensi dan reconnect wajar; sandbox Chromium aktif atau risiko dicatat.
  - Keputusan pengguna 2026-12-24: deploy dan uji dilakukan sendiri oleh pengguna di VM Ubuntu yang sudah ada (`/opt/apps/proofkit`, host `127.0.0.1:8086`, batas RAM 2 GB / CPU 1,5 vCPU). Agent tidak mengakses SSH atau mengubah server.
  - Implementasi siap, BLOCKED menunggu uji pengguna di VM. Dibuat: `Dockerfile` (base/runtime/test; Python 3.12 slim bookworm, Chromium Playwright 1.66.1, Xvfb, x11vnc, websockify, noVNC 1.5.0 dengan sha256 dipin, nginx, supervisord, user non-root), `compose.yaml`, `.dockerignore`, `.env.example`, `deploy/nginx.conf` (cek Origin WebSocket, CSP), `deploy/supervisord.conf`, halaman uji `src/proofkit/poc/` (FastAPI + noVNC: mulai/hentikan browser, buka URL yang diizinkan, cek status follow/like read-only + screenshot bila terverifikasi, baca form di tab form, daftar bukti, hapus sesi), `README.md` (panduan deploy + checklist Gate 1). `BrowserManager`: opsi sandbox via env, ukuran jendela = layar Xvfb, preferensi profil mematikan password manager/autofill, deteksi browser tertutup.
  - Validasi di MacBook (2026-12-24): `ruff check` lulus, `ruff format --check` lulus, `pytest -q` 89 passed; smoke test `uvicorn proofkit.poc.app:app` headless lokal (health, halaman, start/stop browser, URL `example.com` ditolak, observasi tanpa target → `target_mismatch`); `compose.yaml` dan `supervisord.conf` lolos parse YAML/INI. TIDAK divalidasi di Mac: `docker build`, `docker compose config`, `nginx -t` (Docker/nginx tidak terpasang), Xvfb/x11vnc/noVNC, sandbox Chromium di container.
  - Uji VM #1 (2026-12-24, oleh pengguna): `docker compose build` GAGAL pada `playwright install --with-deps chromium` — `libatomic.so.1: cannot open shared object file`. Penyebab (diverifikasi dari source Playwright v1.66.1): driver Node.js bawaan Playwright (Node ≥ 25) ter-link ke libatomic; `nativeDeps.ts` untuk `debian12` hanya mencantumkan `libatomic1` di daftar WebKit, bukan Chromium, dan Dockerfile resmi (`utils/docker/Dockerfile.noble`) memasangnya terpisah. Perbaikan: `libatomic1` ditambahkan ke `apt-get install` sebelum Playwright. Versi Playwright, arsitektur, dan sandbox tidak diubah. Belum diuji ulang di VM.
  - Uji VM #2 (2026-12-24, oleh pengguna): error sama (`libatomic.so.1`). Log menunjukkan langkah `apt-get install` berstatus `CACHED` dan Dockerfile yang dikirim 2,54 kB (repo: 2,78 kB), artinya Dockerfile di VM belum memuat perbaikan `libatomic1`; bukan bukti perbaikan gagal. Ditambahkan `pull_policy: build` di compose agar Compose tidak mencoba pull `proofkit:poc`. Menunggu uji ulang dengan file terbaru.
  - Audit dependency Linux (Playwright v1.66.1, `nativeDeps.ts`, target `debian12-x64`/`arm64` = base `python:3.12-slim-bookworm`): `--with-deps chromium` memasang tools (xvfb, fonts-noto-color-emoji, fonts-unifont, libfontconfig1, libfreetype6, xfonts-scalable, fonts-liberation, fonts-ipafont-gothic, fonts-wqy-zenhei, fonts-tlwg-loma-otf, fonts-freefont-ttf) dan chromium (libasound2, libatk-bridge2.0-0, libatk1.0-0, libatspi2.0-0, libcairo2, libcups2, libdbus-1-3, libdrm2, libgbm1, libglib2.0-0, libnspr4, libnss3, libpango-1.0-0, libx11-6, libxcb1, libxcomposite1, libxdamage1, libxext6, libxfixes3, libxkbcommon0, libxrandr2). Satu-satunya prasyarat di luar daftar itu adalah `libatomic1` (driver Node); kini dipasang di stage `base` sehingga juga tersedia saat runtime dan di stage `test`.
  - Langkah uji pengguna: README bagian "Checklist uji Gate 1" (T06).
- [ ] T07 Audit kapasitas VM yang ada lalu uji kompatibilitas deployment Linux. Audit read-only dulu: CPU/RAM/disk bebas dan beban saat ini, versi Docker/Compose, arsitektur CPU, port & jaringan terpakai, reverse proxy/cloudflared yang sudah ada. Lalu: image `app` untuk Ubuntu (amd64; arm64 bila perlu), user non-root, fonts Noto/emoji, test suite backend lulus di container, compose dengan volume `proofkit-data`, Nginx proxy WebSocket, Cloudflare Tunnel tanpa port publik, Cloudflare Access memblokir akses tanpa login (termasuk `/vnc/ws`). AC: `pytest -q` lulus di container; recreate container mempertahankan DB/bukti/profil; scan port host hanya menunjukkan port yang disengaja (tidak ada); request tanpa Access ditolak.
  - Kapasitas dari pengguna: 2 vCPU, 4 GB RAM (tersedia 2,7 GiB saat audit), disk tersedia 25 GB; ProofKit dibatasi 2 GB RAM (termasuk shm 256 MB) dan 1,5 vCPU di compose. Konsumsi nyata Chromium + Xvfb belum diukur. BLOCKED menunggu uji pengguna: port host, `docker stats`, persistensi volume setelah recreate, sandbox, `docker build --target test` + pytest di Linux, Cloudflare Tunnel/Access (README bagian T07). Validasi JWT Access di aplikasi baru di T12; sebelum itu Access wajib dipasang di Cloudflare sebelum hostname dibuka.
- [ ] T07a Uji ulang di remote browser Linux (bagian live T02–T05): login Google, IG, TikTok oleh pengguna lewat noVNC; observasi follow/like; bila login Google diterima, lanjutkan T05 pada form dummy. AC: hasil per platform tercatat, termasuk apakah Google tetap `rejected` (tanpa bypass).
  - BLOCKED sampai T06–T07 selesai.

**Gate 1:** Catat hasil live per area (lulus/gagal/belum diuji). Jika login/deteksi/remote browser/deployment tidak kompatibel, gunakan jalur manual atau minta keputusan; jangan lanjut UI penuh tanpa keputusan atas keterbatasan.

**Status Gate 1 (2026-12-24): BELUM LULUS.**
| Area | Fixture/otomatis | Live |
|---|---|---|
| Browser manager / sesi | lulus (macOS) | sebagian: headed macOS terbuka; login IG/TikTok belum diuji |
| Google Form contoh (baca struktur) | lulus (sintetis) | struktur tercatat dari salinan teks pengguna; akses otomatis di macOS ditolak login Google |
| Instagram follow/like | lulus | belum diuji |
| TikTok follow/like | lulus | belum diuji |
| Auto-fill + auto-upload Google Form (fitur utama) | belum dibuat | BLOCKED: login Google ditolak di macOS; uji ulang Linux (T07a) + form dummy (T05) |
| Fallback unduh + upload manual | belum dibuat | — (dibangun di T11) |
| Remote browser (Xvfb/noVNC/websockify) | PoC dibuat; API/halaman diuji lokal (tanpa VNC) | belum diuji di VM |
| Deployment Linux di VM yang ada (kapasitas, Docker, Nginx, Tunnel, Access, volume) | Dockerfile/compose dibuat; belum pernah di-build | belum diuji di VM |
| Test suite di Linux container | stage `test` dibuat; belum dijalankan | — |

Fase 2 tidak dimulai sebelum T04, T05, T06, T07, dan T07a memiliki hasil nyata atau keterbatasannya diputuskan pengguna.

## Fase 2 — Core backend
- [ ] T08 Model Pydantic, SQLite migrations/repositories, state machine. AC: FK/unique key, resume, crash recovery, data form terisolasi.
- [ ] T09 Form adapter + parser Indonesia/Inggris: baca struktur live dari remote browser (utama) dan impor teks tempelan/HTML (fallback); data tak tepercaya. AC: link pendek, label/deskripsi, identitas, Follow/Like 3/5/top/latest, field berulang dan section; instruksi ambigu ditandai. Uji fixture tanpa jaringan.
- [ ] T10 Rencana tugas, pemilihan top/pinned/latest, antrean satu target. AC: daftar URL terkonfirmasi tetap setelah restart; blocked/skip tetap belum selesai; tidak ada scraping massal.
- [ ] T11 Evidence service: capture setelah status positif atau manual berlabel, safe paths, atomic write, hash, pemetaan file per kolom, validasi jumlah/tipe/ukuran; fallback pack (unduh per file/ZIP per kolom, teks identitas). AC: file asli utuh, file/kolom/form tidak tertukar, failure tidak menjadi sukses.
- [ ] T11a Form filler/uploader (fitur utama): persetujuan mapping & daftar file, auto-fill identitas (teks/pilihan), auto-upload per kolom, verifikasi attachment, status per kolom, fallback per kolom, deteksi halaman konfirmasi setelah pengguna submit. AC: form/kolom/file tidak tertukar, tidak ada submit otomatis, resume tidak menduplikasi file, kegagalan tidak dilaporkan sukses. Bergantung pada hasil T05/T07a.
- [ ] T12 FastAPI: router profil/form/tugas/bukti/browser/settings, SSE progres, satu `BrowserManager` per proses, validasi Cloudflare Access JWT (production) dan dev bind localhost, Origin check, unduhan aman. Ganti CLI spike. AC: API test lulus; request tanpa JWT valid ditolak di mode production; operasi browser dapat dibatalkan.
- [ ] T13 Workflow end-to-end fixture via API: already followed/liked, menunggu tindakan manual, unknown, blocked, challenge, resume setelah restart, auto-fill/upload sukses, upload gagal → fallback, konfirmasi submit oleh pengguna. AC: state benar, tidak ada false success.

**Gate 2:** Seluruh test backend lulus di macOS dan container Linux; perilaku tidak pasti terlihat di respons API. Uji target live yang diizinkan dan lolos Gate 1.

## Fase 3 — Web UI minimalis
- [ ] T14 Bootstrap `frontend/`: Vite + React + TypeScript + Tailwind + shadcn/ui, pnpm, ESLint, Vitest; layout shell bergaya macOS (sidebar, toolbar, tipografi sistem), light/dark. AC: `pnpm lint`, `pnpm test --run`, `pnpm build` lulus.
- [ ] T15 Remote browser view: komponen noVNC (`@novnc/novnc`), status koneksi, reconnect, scale-to-fit, indikasi login/challenge/rejected, tombol buka target. AC: kontrol penuh lewat `/vnc/ws`; putus koneksi ditangani; tidak ada URL VNC langsung.
- [ ] T16 Setup form (URL; baca live atau impor teks/HTML), review mapping identitas/bukti & target, progress queue, skip/retry, preview bukti. AC: pengguna dapat mengoreksi pemetaan dan melihat persyaratan belum lengkap tanpa coding.
- [ ] T17 Review pengisian/upload: jalankan auto-fill/upload, hasil per kolom, buka form di remote browser untuk submit oleh pengguna; fallback per kolom (unduh per file/ZIP, salin teks identitas, checklist); riwayat, settings, clear session/data dengan konfirmasi. AC: submitted hanya jika halaman konfirmasi terlihat atau ditandai pengguna (berlabel).
- [ ] T18 Uji UI (Vitest), error states, keyboard, light/dark, layar sempit, tanpa "AI slop"; ukur memori Chromium + Xvfb di server nyata. AC: UI tidak freeze, tab browser tidak terus bertambah, angka memori hanya dari pengukuran.

## Fase 4 — Deployment production
- [ ] T19 Docker images (`app`, `web`), `compose.yaml` production (app, web, cloudflared; tanpa `ports:`), `compose.dev.yaml` (bind 127.0.0.1), Nginx config, supervisord, healthcheck, limit resource, log rotation. AC: build bersih; image tidak memuat data runtime/rahasia.
- [ ] T20 Deploy ke VM Ubuntu yang sudah ada (project Compose terpisah, tanpa mengganggu aplikasi lain; pakai ulang cloudflared bila sesuai): Cloudflare Tunnel + Access (hanya identitas pengguna), volume persisten, backup terenkripsi volume, update/rollback. AC: akses tanpa Access ditolak; recreate/update mempertahankan data; tidak ada port baru yang terbuka; aplikasi lain di VM tetap normal dan beban terukur.
- [ ] T21 README ringkas: setup server, variabel lingkungan, Cloudflare Tunnel/Access, cara pakai, fallback manual, lokasi data/backup, reset sesi, keterbatasan platform (status login Google di remote browser dan kapan fallback dipakai). Opsional setelah MVP: PDF/gabungan bukti jika form menuntut.

## Quality gate tiap fase
```sh
uv run ruff check .
uv run ruff format --check .
uv run pytest -q
# setelah frontend ada:
pnpm --dir frontend lint
pnpm --dir frontend test --run
pnpm --dir frontend build
```
Live check bukan bagian CI otomatis. Catat hasil nyata dan masalah terbuka; dilarang mengirim form sungguhan saat pengujian tanpa izin khusus.
