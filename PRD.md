# PRD — ProofKit (MVP)

## 1. Konteks dan target
Anggota Humas menerima link Google Form dari koordinator berisi persyaratan media partner, sponsor, atau kegiatan sejenis: Follow Instagram/TikTok, Like postingan tertentu atau 3/5 postingan teratas, dan unggah screenshot sebagai bukti. Pekerjaan paling merepotkan adalah mengambil screenshot dan mengunggahnya per kolom.

Target: **satu pengguna (pemilik instalasi)**. ProofKit adalah hosted web application pribadi yang berjalan di server rumah (Ubuntu Server di Proxmox, Docker Compose) dan diakses dari browser melalui Cloudflare Tunnel, dilindungi Cloudflare Access. Tidak ada registrasi, akun aplikasi, multi-user, atau admin dashboard. Jika anggota lain ingin memakai, mereka menjalankan instalasi sendiri.

Browser untuk Instagram/TikTok berjalan di server (Chromium headed di Xvfb) dan ditampilkan ke pengguna sebagai **remote browser** melalui noVNC di halaman web. Pengguna login, Follow, dan Like sendiri di remote browser tersebut.

## 2. Status kompatibilitas Google Form (hasil Fase 1)
- **Auto-fill identitas dan auto-upload screenshot ke Google Form adalah fitur utama MVP** (koreksi pengguna 2026-12-24). Unduh + upload manual hanya fallback bila otomasi gagal atau tidak kompatibel.
- Kendala terbuka: Google menolak login di browser yang dikendalikan Playwright saat diuji di macOS (Chromium dan Brave, 2026-12-24: `accounts.google.com/v3/signin/rejected`, "Browser atau aplikasi ini mungkin tidak aman"). Form contoh mewajibkan login Google, dan kolom upload Google Forms selalu membutuhkan login.
- Status: **BLOCKED pada konfigurasi saat ini.** Pada 2026-12-26, login Google di Chromium remote pada VM Linux juga berakhir di `signin/rejected` (T07a). Google Picker belum diuji (T05). Uji auto-fill dan auto-upload pada form dummy yang mewajibkan login menunggu jalur login yang diterima Google atau keputusan pengguna. Untuk form yang perlu dikerjakan sekarang, pengguna dapat membuka dan menangani form secara manual di browser lokal. Fitur fallback ProofKit masih dijadwalkan di T11.

## 3. Alur utama
1. Pengguna membuka ProofKit (melewati Cloudflare Access) dan mengatur identitas sekali (nama, NIM, organisasi, divisi, jabatan, sie, email, WhatsApp, username IG/TikTok; kolom opsional mengikuti form).
2. Masukkan satu URL Google Form (`forms.gle` atau URL responden `docs.google.com/forms/.../viewform`). Login Google/IG/TikTok dilakukan pengguna di remote browser sesuai kebutuhan; sesi tersimpan di persistent browser profile.
3. Aplikasi membuka form di remote browser dan membaca pertanyaan, deskripsi, link, pilihan, kolom upload, dan batas file yang terlihat secara read-only. Fallback jika form tidak dapat dibaca: pengguna menempel teks halaman atau mengunggah HTML halaman form. Tampilkan rencana persyaratan dan pemetaan kolom (identitas → kolom teks/pilihan, bukti → kolom upload) untuk dikonfirmasi/dikoreksi. Form multi-section diperiksa sesuai alur yang dipilih pengguna; yang belum terbaca ditampilkan sebagai keterbatasan.
4. Buka target satu per satu di remote browser. Periksa status Follow/Like yang terlihat secara read-only. Jika sudah terpenuhi, tangkap screenshot asli otomatis. Jika belum, tunggu pengguna melakukan tindakan sendiri, lalu periksa ulang. Status tidak pasti: tawarkan bukti manual berlabel dengan review pengguna, bukan verifikasi otomatis.
5. Untuk Like teratas, pengguna dapat menyetujui profil dan jumlah target saat memulai. ProofKit mengambil daftar sesuai urutan grid profil (termasuk pinned kecuali instruksi lain), lalu langsung memeriksa status tiap postingan. Pengguna dapat memasukkan URL satu per satu untuk memilih target tertentu atau melengkapi grid yang tidak terbaca. Gunakan urutan tanggal untuk "Terbaru" jika dapat dibuktikan. Simpan daftar URL target agar tetap saat ada postingan baru.
6. Screenshot viewport remote browser, satu file per Follow/Like, disimpan di persistent volume per form/akun, dengan preview di web dan file asli dipertahankan. Bukti terpisah adalah default; gabungan/PDF hanya fallback opsional jika form mengharuskan dan pengguna menyetujui.
7. Akun privat, request pending, link rusak, konten dihapus, sesi habis, challenge, atau status tidak jelas: tandai belum selesai dengan alasan. Pengguna dapat skip sementara, retry, atau melanjutkan tugas lain. Jangan menurunkan syarat wajib.
8. **Auto-fill dan auto-upload:** setelah pemetaan dan daftar file dikonfirmasi, aplikasi mengisi kolom identitas (teks/pilihan) dan mengunggah screenshot yang cocok ke tiap kolom upload melalui antarmuka responden Google Forms di remote browser. Tampilkan hasil per kolom (terisi/terlampir/gagal) dengan nama file yang terlihat. Jika tipe/jumlah/ukuran tidak cocok atau upload gagal, hentikan kolom itu dan tawarkan fallback. Jangan upload bukti dari form lain.
9. **Fallback manual** (per kolom atau seluruh form): halaman bukti menyediakan unduh per file/ZIP per kolom dan teks identitas siap salin; pengguna mengisi dan mengunggah sendiri.
10. Review akhir di remote browser. Pengguna sendiri menekan Submit. Aplikasi mencatat submitted hanya jika halaman konfirmasi Google Forms benar-benar terlihat; pada jalur fallback hanya jika pengguna menandainya (label "ditandai pengguna"). Tidak ada auto-submit atau retry submit.

## 4. MVP wajib
- Single-user, satu form aktif, profil identitas, satu persistent browser profile di server.
- Remote browser di halaman web (noVNC) dengan status koneksi, tombol buka target, dan indikasi login/challenge.
- Pembacaan form dari remote browser (read-only) dengan fallback teks/HTML; parser rule-based (Indonesia/Inggris), ekstraksi link, koreksi pemetaan manual.
- Antrean tugas Follow IG/TikTok dan Like post/Reels/video IG/TikTok, jumlah 3/5 atau eksplisit yang dikonfirmasi. Tidak auto-follow/like.
- Status per tugas, skip/retry, resume dari SQLite setelah restart container, screenshot asli dengan preview, pemetaan bukti per kolom.
- **Auto-fill identitas dan auto-upload screenshot per kolom** di remote browser dengan verifikasi attachment dan hasil per kolom; submit oleh pengguna.
- Fallback: unduh per file/ZIP per kolom, teks identitas siap salin, checklist kolom yang ditandai pengguna.
- Riwayat form, hapus bukti/data dengan konfirmasi, clear browser session. Jangan simpan screenshot di SQLite.
- UI minimalis, clean, terinspirasi macOS: halaman form/progress, remote browser, profil identitas, bukti dan riwayat, settings. Label Indonesia, state error jelas, navigasi keyboard, tanpa dekorasi berlebihan ("AI slop"). Target utama browser desktop; layout tidak boleh rusak di layar sempit.

## 5. Penyimpanan, keamanan, dan privasi
- Data (database, screenshot, profil browser, log) berada di persistent Docker volume di server pengguna; tidak dikirim ke layanan lain selain lalu lintas normal ke Instagram/TikTok/Google dan Cloudflare Tunnel. Hanya file yang dipetakan dan disetujui yang diunggah ke Google Form tujuan.
- Akses production hanya melalui Cloudflare Access untuk identitas pengguna. Port VNC, websockify, debugging browser, dan API tidak dipublikasikan.
- Login Google dan media sosial dilakukan pengguna di situs resmi lewat remote browser; ProofKit tidak meminta atau menyimpan password secara eksplisit, dan password manager Chromium dinonaktifkan. Profil browser berisi cookie sesi dan diperlakukan sebagai data sensitif.
- Sediakan clear session yang jelas efeknya, serta hapus data/bukti melalui konfirmasi. Simpan bukti sampai dihapus pengguna. File yang sudah diunggah ke Google tidak terhapus saat file di server dihapus.

## 6. Di luar scope
Auto-follow/like, bot engagement, auto-submit Google Form, bypass penolakan login Google, multi-form aktif/batch, komentar/share/subscribe, multi-user/registrasi/admin dashboard, PostgreSQL/Redis/antrian eksternal, scraping masif, bypass challenge, AI/LLM, auto-submit, aplikasi desktop/mobile native.

## 7. Acceptance criteria
- Pengguna dapat menyiapkan satu form (dibaca dari remote browser, atau teks/HTML sebagai fallback) dan mengoreksi persyaratan tanpa coding; link yang tidak dipahami tetap terlihat.
- Remote browser dapat dipakai untuk login dan Follow/Like manual dari browser pengguna melalui Cloudflare Tunnel; tidak ada port VNC/debugging yang terbuka.
- Status positif/negatif/unknown/pending/challenge tidak tertukar; screenshot asli hanya setelah verifikasi atau aksi manual berlabel.
- Profil dan jumlah postingan teratas dapat disetujui bersama sebelum mulai. Pinned mengikuti urutan grid. Target tetap saat resume, dan bukti sesuai akun, post, kolom, serta form.
- Restart/recreate container mempertahankan antrean, file, sesi browser, dan riwayat.
- Pada form dummy: identitas terisi dan tiap kolom upload memuat tepat file yang dipetakan (terlihat di UI form), kolom gagal dilaporkan dengan fallback; tidak ada submit otomatis.
- Fallback per kolom berisi tepat file yang dipetakan dan dapat diunduh.

## 8. Referensi validasi
Contoh koordinator: https://forms.gle/51kCpouBeofHuAit9 — diakses read-only 2026-12-24: redirect ke login Google (form wajib login). Struktur dari salinan teks pengguna: NAMA, NIM (teks), JABATAN, SIE (pilihan), FOLLOW IG @instiki.developer.club (upload 1 image ≤10 MB), LIKE 5 POSTINGAN TERATAS (upload ≤5 image ≤10 MB/file); detail di TASKS T03. Jangan kirim respons atau unggah file ke form ini untuk pengujian; uji auto-fill/upload memakai form dummy milik pengguna dengan struktur serupa.
