# ARCHITECTURE — ProofKit

## 1. Desain
Hosted web application single-user dalam **satu container** `proofkit` (keputusan deployment 2026-12-24: sumber daya VM terbatas, deploy manual oleh pengguna). Frontend React SPA berbicara dengan backend FastAPI melalui Nginx di container yang sama. Backend adalah **satu proses** (uvicorn, satu worker) yang memiliki satu Playwright persistent context Chromium headed di display Xvfb. Layar Xvfb diteruskan ke pengguna lewat x11vnc → websockify → noVNC di frontend. Semua akses dari Internet melalui Cloudflare Tunnel dan Cloudflare Access.

```text
Browser pengguna ─HTTPS─> Cloudflare Access ─> cloudflared (sudah ada/di host) ─> 127.0.0.1:8086 (host)
container proofkit (non-root, supervisord):
  nginx :8080 ── /            → 127.0.0.1:8000 (FastAPI: halaman, /api/*)
              ├─ /websockify  → 127.0.0.1:6080 (websockify, cek Origin) → x11vnc 127.0.0.1:5900
              └─ /novnc/      → aset noVNC statis (dipin versi + checksum)
  Xvfb :99 ─ Chromium (Playwright, transport pipe, tanpa port debugging)
volume proofkit-data → /data (proofkit.db, browser-profile/, evidence/, logs/)
```

Prinsip:
- Hanya Nginx yang dipetakan, dan hanya ke `127.0.0.1:8086` di host. x11vnc, websockify, dan uvicorn listen di 127.0.0.1 dalam container.
- Satu proses backend memegang `BrowserManager`; jangan jalankan beberapa worker uvicorn. Lock `flock` pada profil mencegah instance ganda.
- Operasi browser berjalan sebagai task asyncio dengan batas waktu dan `CancelToken`; frontend menerima progres via Server-Sent Events. Tidak ada polling latar ke situs sosial.
- SQLite via repository, transaksi pendek, WAL.

## 2. Struktur repositori
```text
AGENTS.md  PRD.md  ARCHITECTURE.md  TASKS.md
pyproject.toml  uv.lock  .gitignore
src/proofkit/                 # backend Python (paket yang sudah ada dipertahankan)
  __main__.py                 # CLI spike dev (sementara; diganti API)
  poc/                        # PoC Gate 1: FastAPI minimal + halaman uji noVNC (diganti api/ + frontend di T12/T14)
  settings.py                 # path data: PROOFKIT_DATA_DIR (/data di container)
  models.py                   # Pydantic models/enums
  api/                        # FastAPI app, routers, SSE, auth Cloudflare Access
  core/                       # workflow, queue, state transitions
  automation/
    browser.py                # persistent context, lock, timeout/cancel, gate detection
    google_forms.py           # validasi URL, baca struktur (live read-only / fallback HTML-teks)
    form_filler.py            # auto-fill identitas + auto-upload per kolom (tanpa submit)
    google_forms_extract.js
    social.py, instagram.py, tiktok.py   # observasi read-only
  evidence/                   # capture, fallback pack per kolom, optional composition
  storage/                    # SQLite schema, migrations, repositories
tests/                        # pytest: fixtures/, unit/, integration/
frontend/                     # Vite + React + TS + Tailwind + shadcn/ui, Vitest, ESLint
Dockerfile                    # stage base/runtime/test: Python 3.12 + Chromium + Xvfb + x11vnc + websockify + noVNC + nginx + supervisord
compose.yaml                  # satu service proofkit, 127.0.0.1:8086, limit RAM 2 GB / CPU 1,5, volume proofkit-data
.dockerignore  .env.example  README.md (panduan deploy manual)
deploy/
  nginx.conf                  # routing + header keamanan + cek Origin WebSocket
  supervisord.conf            # Xvfb, x11vnc, websockify, uvicorn, nginx
```

## 3. Remote browser
- Xvfb `:99` resolusi tetap (`PROOFKIT_SCREEN`, default 1280×960×24). Chromium dibuka dengan `--window-size` = layar dan `no_viewport`, sehingga halaman mengikuti jendela dan screenshot sama dengan yang terlihat di noVNC (tanpa window manager).
- Chromium diluncurkan Playwright `launch_persistent_context(headless=False)` dengan `DISPLAY=:99`, `user_data_dir=/data/browser-profile`, transport pipe (tanpa `--remote-debugging-port`). Preferensi profil menonaktifkan password manager dan autofill kredensial.
- x11vnc hanya listen `127.0.0.1:5900` di dalam container (`-localhost`, `-shared`, `-forever`); websockify `127.0.0.1:6080`; Nginx meneruskan `/websockify` dengan header Upgrade dan menolak Origin yang berbeda dari Host. Port 5900/6080/8000 tidak pernah dipetakan.
- PoC Gate 1 memakai halaman HTML/JS minimal yang memuat `core/rfb.js` noVNC dari container. Frontend final memakai `@novnc/novnc` (RFB) di komponen React; status koneksi, reconnect, scale-to-fit, mode view-only saat aplikasi sedang memeriksa status (input pengguna tetap diizinkan untuk login/Follow/Like).
- Proses Xvfb, x11vnc, websockify, uvicorn, dan nginx diawasi supervisord di container `proofkit` (user non-root, `cap_drop: ALL`, `no-new-privileges`); health check memanggil `/api/health` lewat Nginx.
- Chromium sandbox: default aktif (`PROOFKIT_CHROMIUM_SANDBOX=true`, butuh user namespace di container). Docker default seccomp/AppArmor Ubuntu bisa menolaknya; `false` hanya boleh setelah dicatat sebagai risiko dan disetujui pengguna.
- Font: sertakan font Noto (termasuk emoji/CJK) agar screenshot IG/TikTok terbaca.

## 4. Browser lifecycle dan batasan
- Satu persistent context, satu tab sosial, satu tab form, dan tab transient seperlunya (login, dialog Google Picker); tutup tab transient setelah dipakai. Clear session menghentikan context dan menghapus profil.
- Login (Google, IG, TikTok) oleh pengguna di situs resmi lewat remote browser; aplikasi tidak menangani password. Login/challenge/penolakan (`login_required`, `challenge`, `rejected`) menghentikan otomasi dan menunggu pengguna atau jalur manual. Tidak ada bypass atau retry paksa.
- Observasi memakai halaman normal dan locator semantik dengan pengecekan terbatas. Unknown tidak pernah sukses. Tidak ada API tersembunyi, scraping latar, atau klik engagement.
- URL: Google Form hanya HTTPS `forms.gle` atau responder `docs.google.com/forms/d/e/.../viewform` (tolak edit URL); social URL hanya host yang didukung, target dikonfirmasi. Isi halaman/form adalah data tak tepercaya. Tidak auto-navigate link eksternal.
- Google Form dibuka di tab form remote browser hanya untuk URL yang dikonfirmasi. Login Google berakhir di `rejected` pada macOS dan pada Chromium remote VM Linux (T07a, 2026-12-26). Jika `rejected`/challenge, hentikan otomasi form dan pakai fallback manual.

## 5. API dan keamanan
- REST JSON di `/api/*`, SSE di `/api/events`. Endpoint utama: profil, form (buat dari URL; baca live atau impor teks/HTML), rencana/tugas, aksi tugas (buka target, cek status, capture, skip, retry), pengisian form (preview rencana isi, jalankan auto-fill/upload per kolom, status per kolom, batalkan), bukti (preview, unduh fallback per file/kolom), browser (status, clear session), settings.
- Production: setiap request harus membawa `Cf-Access-Jwt-Assertion` yang valid (tanda tangan JWKS tim, `aud` aplikasi); tanpa itu ditolak 401, termasuk WebSocket VNC (Nginx `auth_request` ke API). Mode dev tanpa Access hanya boleh bind `127.0.0.1`.
- Request yang mengubah state wajib JSON dan Origin sama. Unduhan bukti divalidasi terhadap form/kolom (cegah path traversal).
- Log tanpa cookie, token, atau isi identitas lengkap.

## 6. Data model (SQLite)
UUID, timestamp UTC, FK, migrasi, unique key eksplisit, transaksi. Single-user: satu baris `profile`.

| Table | Main columns |
|---|---|
| `profile` | id, name, nim, organization, division, email, whatsapp, ig_username, tiktok_username |
| `forms` | id, url, canonical_url, title, source_kind (live/text/html), state, created_at, submitted_at, submitted_source (confirmation_page/user_marked) |
| `fields` | id, form_id, section_key, field_key, label, description, type, required, constraints_json, mapping_json |
| `tasks` | id, form_id, platform, action, target_url, target_identity, ordinal, status, reason, checked_at |
| `evidence` | id, task_id, relative_path, sha256, captured_at, verification_mode |
| `field_evidence` | field_id, evidence_id, position, upload_state, upload_error, last_checked_at, user_marked_uploaded_at |

Unique task key dalam form: platform + action + URL target ternormalisasi. Bukti harus milik form yang sama. Tidak ada password, cookie, blob screenshot, atau token di DB.

Task status: `pending`, `waiting_user`, `verified`, `manual_review`, `evidence_saved`, `blocked`, `skipped`, `error`. `verified` butuh observasi positif read-only untuk target yang benar; bukti manual berlabel dan butuh review. `blocked`/`skipped` belum selesai. Form status: `draft`, `in_progress`, `review`, `submitted`, `submission_unknown`. Upload status per kolom/file: `pending`, `uploading`, `attached`, `failed`, `needs_recheck`, `manual_fallback`. Saat restart, cek ulang attachment di UI form; DB tidak dianggap sama dengan state browser. Tidak ada retry otomatis untuk upload/submit yang tidak pasti.

## 7. Parser dan evidence
- Pembacaan form utama: `extract_visible_form` pada tab form remote browser (read-only). Fallback: `google_forms_extract.js` pada HTML yang diunggah pengguna via `set_content`, atau parser teks tempelan; semua isi adalah data tak tepercaya. Kenali Follow/Ikuti, Like/Sukai, top/teratas, terbaru, angka. Simpan teks sumber. Intent tidak jelas/bertentangan wajib dikoreksi. Identitas kolom diskop per section.
- Daftar post dibekukan per form setelah dibaca dari profil dan jumlah yang disetujui atau dari URL yang dimasukkan pengguna. Urutan top grid termasuk pinned kecuali instruksi lain. Urutan terbaru berdasarkan tanggal perlu bukti atau pilihan manual.
- Observasi status memeriksa gate, identitas target, overlay, dan label stabil sebelum capture. `Requested`, UI ambigu, dan konten tak terakses bukan verified.
- Capture viewport nyata (`page.screenshot`) tanpa mengubah DOM; tulis PNG atomik di `/data/evidence/<form-slug>_<form-uuid>/<platform>/<handle>_<action>_<nn>_<task-id>.png`, hash, validasi file sebelum mengubah status.
- Auto-fill (`form_filler.py`): isi kolom teks/pilihan dari profil sesuai mapping yang disetujui, dengan locator semantik per kolom (label + section), lalu baca ulang nilainya. Tidak menekan Submit/Next tanpa persetujuan alur section.
- Auto-upload: per kolom upload, validasi jumlah/MIME/ukuran terhadap batas yang terlihat, buka dialog upload Google Forms, lampirkan file lewat mekanisme file chooser/`set_input_files` Playwright yang standar di dalam dialog (Google Picker, kemungkinan iframe — belum diverifikasi, T05), lalu verifikasi nama file terlampir di kolom yang benar. Gagal/tidak pasti → `failed`/`needs_recheck` + fallback, tanpa retry paksa.
- Fallback pack: per kolom, daftar file terurut sesuai mapping; unduhan per file dan ZIP per kolom dibuat on-demand dari file asli; teks identitas siap salin. Google Forms API tidak mendukung submit responden; jangan buat workaround API tersembunyi.

## 8. Deployment
- Target: VM Ubuntu Server yang **sudah ada** di Proxmox dan sudah menjalankan aplikasi Docker lain. Sebelum deploy, audit kapasitas dan konflik (read-only): CPU/RAM/disk bebas, beban container yang ada, versi Docker Engine/Compose, arsitektur CPU, jaringan Docker dan port yang terpakai, cloudflared/Nginx/reverse proxy yang sudah berjalan. VM baru hanya diusulkan jika audit menunjukkan kapasitas atau isolasi tidak memadai. Perkiraan kebutuhan ProofKit (Chromium headed + Xvfb) harus diukur, bukan diasumsikan.
- Spesifikasi dari pengguna (2026-12-24): VM 2 vCPU / 4 GB RAM, RAM tersedia 2,7 GiB, storage tersedia 25 GB; lokasi `/opt/apps/proofkit`; host port `127.0.0.1:8086`; batas gabungan ProofKit RAM 2 GB dan CPU 1,5 vCPU. Deploy dilakukan manual oleh pengguna (agent tidak mengakses SSH/mengubah server).
- ProofKit adalah project Compose terpisah (`name: proofkit`, volume `proofkit-data`) agar tidak mengganggu aplikasi lain. cloudflared yang sudah ada/di host diarahkan ke `127.0.0.1:8086`; Cloudflare Access wajib aktif sebelum hostname dibuka.
- Image multi-stage berbasis `python:3.12-slim-bookworm`: `uv sync --frozen`, `playwright install --with-deps chromium`, Xvfb, x11vnc, websockify, noVNC 1.5.0 (sha256 dipin), nginx, supervisord; user non-root `proofkit` (uid 10001). Stage `test` menjalankan pytest di Linux.
- Compose: satu service, `ports: 127.0.0.1:${PROOFKIT_HOST_PORT:-8086}:8080` saja, `mem_limit`/`memswap_limit` 2g (termasuk `shm_size` 256m), `cpus` 1.5, `pids_limit` 512, `init`, log rotation.
- Volume bernama `proofkit-data` → `/data`; backup volume = backup data sensitif (profil berisi sesi), simpan terenkripsi.
- Batas resource (memori Chromium), restart policy, healthcheck, log rotation. Zona waktu container UTC; tampilan lokal di frontend.

## 9. Tests dan referensi
- Backend: unit (parser, mapping, status rules, paths, migrations, state machine, auth), integration fixture Playwright headless (gate, observasi, capture, cancel), API test FastAPI.
- Frontend: Vitest (komponen, state), ESLint.
- Form filler: fixture lokal yang meniru kolom teks/pilihan/upload (termasuk dialog dalam iframe) untuk mapping, validasi file, verifikasi attachment, kegagalan, dan jaminan tanpa submit. Live hanya pada form dummy milik pengguna.
- Deployment/remote: smoke test di container Linux (Xvfb + Chromium headed + VNC handshake via websockify), cek tidak ada port publik, persistensi volume setelah recreate, dampak resource terhadap aplikasi lain di VM. Live check hanya dengan izin; tidak ada login di CI; tidak ada upload/submit ke form produksi.

Referensi:
- https://playwright.dev/python/docs/api/class-browsertype#browser-type-launch-persistent-context
- https://playwright.dev/python/docs/screenshots
- https://playwright.dev/python/docs/docker
- https://playwright.dev/python/docs/input#upload-files
- https://github.com/novnc/noVNC
- https://developers.cloudflare.com/cloudflare-one/identity/authorization-cookie/validating-json/
- https://developers.google.com/workspace/forms/api/reference/rest
