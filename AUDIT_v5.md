# Catatan audit dan pembaruan SIPINANG v5

Tanggal: 5 Desember 2026
Basis pemeriksaan: source code SIPINANG v4 pada sesi pengembangan ini.

## Perubahan v5

1. Menambah migrasi aditif `is_active` pada tabel `diseases`, `symptoms`, dan `rules`.
2. Menyediakan edit data hama/penyakit, gejala, serta CF pakar/catatan/sumber pada aturan.
3. Menyediakan aktif/nonaktif tanpa menghapus baris data. Data nonaktif tidak ikut dihitung dalam diagnosis dan tidak ditampilkan pada halaman informasi.
4. Memisahkan impor Excel menjadi pratinjau dan konfirmasi. Pratinjau divalidasi, disimpan sementara pada direktori privat dalam `instance`, terikat ke token sesi Admin, dan kedaluwarsa setelah 24 jam.
5. Menambahkan backup SQLite dan pemulihan database yang memvalidasi integritas, tabel inti, kolom inti, foreign key, dan menolak database dengan trigger. Sistem menyimpan snapshot database sebelum pemulihan.
6. Menambahkan `admin_audit` untuk mencatat tambah/ubah/aktif/nonaktif/impor/backup/pemulihan basis pengetahuan.
7. Menambah pengujian otomatis untuk fungsi baru.

## Pemeriksaan yang berhasil dilakukan di lingkungan pembuatan

- `python -m py_compile app.py reset_admin_password.py tests/test_app.py` berhasil.
- Parsing seluruh template Jinja berhasil.
- Parsing HTML template dengan parser bawaan Python berhasil.
- Pemeriksaan JavaScript dengan `node --check static/app.js` berhasil (jika Node tersedia).
- Pemeriksaan struktur arsip ZIP dan berkas source berhasil.

## Pemeriksaan yang belum dapat dijalankan

Dependensi Flask, Flask-Login, dan Flask-WTF tidak tersedia pada lingkungan pembuatan. Instalasi melalui pip gagal karena lingkungan tidak dapat menyelesaikan DNS/network paket. Karena itu, tes integrasi Flask belum dapat dijalankan di sini. Semua tes v4/v5 disertakan untuk dijalankan pada laptop Windows setelah `setup_windows.bat` memasang dependensi. Jangan menganggap tes integrasi sudah lulus sebelum hasil perintah unittest berhasil di laptop.

## Catatan keamanan dan penggunaan

- Fitur restore database mengganti database aktif dan mengakhiri sesi login. Sistem menyimpan snapshot sebelum restore di `instance/backups`. Gunakan hanya backup SIPINANG yang dapat dipercaya dan lakukan restore saat aplikasi lokal hanya dioperasikan satu Admin.
- Backup memuat hash password, data pengguna, basis pengetahuan, riwayat, dan log Admin; file harus disimpan privat.
- Batas unggahan dinaikkan menjadi 20 MB untuk mendukung file backup; tetap gunakan file yang memang diperlukan.
- Aplikasi masih untuk pengembangan lokal, bukan deployment internet siap produksi. Sebelum publikasi, diperlukan pengujian regresi penuh pada Windows, audit keamanan, server WSGI, HTTPS, secret key produksi, pembatasan akses backup, dan rencana pemulihan teruji.
- Basis pengetahuan tetap tidak diisi dengan hama/penyakit atau bobot CF yang dikarang.
