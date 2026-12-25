# SIPINANG — Sistem Pakar Berbasis Web (v5: Manajemen Data, Backup, dan Audit)

Aplikasi web Python untuk proyek **Mendiagnosis Hama dan Penyakit Tanaman Pinang Menggunakan Metode Certainty Factor**.

## Menjalankan di Windows

1. Pastikan Python 3.12 atau yang lebih baru sudah terpasang. Jika baru memasang Python, centang `Add Python to PATH`.
2. Klik dua kali `setup_windows.bat` saat pertama kali memakai proyek di komputer ini. Pastikan ada koneksi internet untuk mengunduh paket Python. Jika Python di `.venv` tidak bisa dijalankan atau versinya terlalu lama, skrip menyimpan folder tersebut sebagai `.venv-lama-<angka>` dan membuat lingkungan baru.
3. Klik dua kali `run_sipinang.bat` dan biarkan jendela terminal terbuka. Kunjungi [SIPINANG](http://127.0.0.1:5000) di browser.
4. Untuk menghentikan server, tekan `Ctrl + C` di terminal. Untuk menjalankan lagi, ulangi langkah 3.

Saat memindahkan proyek, tinggalkan folder `.venv` dan `.venv-lama*` di komputer asal. Jika database sudah memuat akun Admin, gunakan akun tersebut. Kata sandi awal hanya ditampilkan saat akun dibuat. Jika basis pengetahuan masih kosong, Admin perlu memasukkan data hama/penyakit, gejala, dan aturan CF yang sudah divalidasi. File Excel bawaan hanya berisi format dan panduan pengisian.

## Vercel dan Supabase

Versi lokal tetap menggunakan SQLite. Di Vercel, SIPINANG membaca koneksi PostgreSQL dari `POSTGRES_URL` milik integrasi Supabase atau dari `SIPINANG_POSTGRES_URL`. Aplikasi menggunakan tabel pada skema privat `sipinang`. Perhitungan CF dan pembacaan Excel sama pada kedua versi.

1. Hubungkan proyek Vercel ke proyek Supabase khusus SIPINANG. Gunakan koneksi pooler transaksi untuk aplikasi. Simpan `SIPINANG_SECRET_KEY` acak minimal 32 karakter di pengaturan Production. Gunakan proyek database terpisah untuk pengujian.
2. Jalankan `provision.py` sekali dari komputer yang memiliki basis pengetahuan SQLite. Atur `SIPINANG_POSTGRES_URL` dengan koneksi langsung atau pooler sesi dan `SIPINANG_ADMIN_PASSWORD` dengan sandi awal baru minimal 12 karakter di lingkungan proses lokal. Skrip membaca `instance/sipinang.db` dalam mode baca saja, memindahkan tabel diagnosis, gejala, dan aturan, lalu membuat akun admin baru. Skrip membatalkan transaksi jika skema sudah ada atau isi salinan berbeda. Akun dan riwayat lokal tetap di komputer asal.
3. Jalankan `python provision.py --verify` untuk memeriksa kesamaan seluruh kolom dengan database sumber. Hapus variabel inisialisasi dari sesi lokal setelah proses selesai. Jangan masukkan kunci, sandi, Excel asli, atau database lokal ke Git.
4. Publikasikan dari direktori utama. Uji beranda, tampilan CSS, login, diagnosis, dan riwayat melalui HTTPS. Ganti sandi admin saat pertama masuk.

Di Vercel ukuran permintaan impor dibatasi 4 MB. Pratinjau disimpan di PostgreSQL dan hanya berlaku selama 24 jam. Untuk cadangan cloud, gunakan `pg_dump` dengan opsi `--schema=sipinang --format=custom` melalui koneksi langsung atau pooler sesi. Uji pemulihan melalui `pg_restore` pada database terpisah. Fitur unduh dan pemulihan berkas SQLite di halaman Admin hanya tersedia saat menggunakan SQLite.

## Pembaruan v4

- Penyegaran tampilan beranda, navigasi, diagnosis, hasil diagnosis, informasi, Admin, dan riwayat.
- Navigasi mobile dengan status aksesibel.
- Pencarian gejala di halaman diagnosis, penghitung gejala terpilih, dan tombol atur ulang.
- Pencarian data pada halaman informasi serta filter daftar data/aturan pada halaman Admin.
- Nama file Excel yang dipilih ditampilkan sebelum diunggah.
- Hasil CF menampilkan perbandingan diagnosis, jumlah gejala pendukung, dan rincian kontribusi gejala.
- Penambahan pengujian otomatis untuk autentikasi, pembatasan Admin, perhitungan CF, pemisahan riwayat, serta impor Excel.


## Pembaruan v5 — Pengelolaan basis pengetahuan

- Admin dapat mengedit data hama/penyakit, termasuk nama lokal/ilmiah, deskripsi, penanganan, pencegahan, serta referensi.
- Admin dapat mengedit kode, nama, dan deskripsi gejala.
- Admin dapat mengubah CF pakar, catatan pakar, dan sumber untuk setiap aturan.
- Data diagnosis, gejala, dan aturan dapat dinonaktifkan/diaktifkan tanpa dihapus permanen. Data nonaktif tidak dipakai dalam proses diagnosis dan tidak ditampilkan kepada pengguna umum.
- Impor Excel memiliki langkah pratinjau dan konfirmasi sebelum database diubah. File pratinjau terikat ke sesi Admin dan kedaluwarsa setelah 24 jam. Struktur dan konflik data diperiksa sebelum disimpan.
- Admin dapat mengunduh backup SQLite dan memulihkan database dari file backup SIPINANG. Sebelum pemulihan, sistem membuat snapshot database yang sedang aktif.
- Aktivitas perubahan basis pengetahuan, impor, backup, dan pemulihan dicatat dalam log Admin.
- Migrasi database v5 bersifat aditif: menambah kolom status aktif dan tabel audit tanpa menghapus akun, pengetahuan, atau riwayat lama.

## Menjalankan dan memperbarui ke v5 di Windows 11

Jika memperbarui dari v4:

1. Hentikan server v4 dengan `Ctrl + C`.
2. Buat salinan cadangan seluruh folder `instance` dari v4. Folder ini memuat database dan secret key lokal.
3. Ekstrak SIPINANG v5 ke folder baru, terpisah dari v4.
4. Salin folder `instance` dari v4 ke folder v5. Jangan menimpa source code v5 dan jangan menghapus salinan cadangan.
5. Jalankan `setup_windows.bat` sekali untuk membuat virtual environment dan memasang dependensi. Bila `.venv` belum ada, batch file membuatnya.
6. Jalankan `run_sipinang.bat`, kemudian buka `http://127.0.0.1:5000`.
7. Login memakai akun yang sudah ada. Database akan dimigrasikan otomatis ketika aplikasi pertama kali dijalankan dengan source v5.
8. Buka Admin dan periksa data aktif/nonaktif, fungsi edit, backup, serta pratinjau Excel.

Jangan salin folder `.venv` dari versi sebelumnya. Jangan menyalin file database terpisah tanpa `secret_key.txt` saat melakukan pemindahan lengkap, karena sesi login yang lama tidak akan cocok jika secret key berubah.

## Mengelola data dari Admin

### Mengedit basis pengetahuan

1. Login sebagai Admin dan buka halaman Admin.
2. Pada bagian daftar Hama/penyakit atau Gejala, buka `Edit data` / `Edit gejala`.
3. Ubah field yang dibutuhkan, lalu tekan `Simpan perubahan`.
4. Untuk aturan CF, buka `Edit aturan`, ubah nilai CF pakar hanya berdasarkan hasil validasi, tambahkan catatan dan sumber, lalu simpan.

### Menonaktifkan data

Gunakan tombol `Nonaktifkan` untuk menghentikan penggunaan sementara suatu diagnosis, gejala, atau aturan. Data tetap berada di database dan bisa diaktifkan kembali. Jangan gunakan penghapusan permanen kecuali memang diperlukan dan sudah ada backup.

### Pratinjau impor Excel

1. Unduh template dan isi berdasarkan hasil wawancara/validasi.
2. Unggah ke bagian Impor Massal.
3. SIPINANG memeriksa kolom, bobot CF, kode/nama gejala, pasangan yang berulang, serta konflik dengan database.
4. Periksa tabel pratinjau. Pada tahap ini database belum berubah.
5. Tekan `Konfirmasi dan simpan data` hanya jika seluruh isi benar dan telah divalidasi.

Pratinjau diikat ke sesi Admin yang mengunggah dan hanya berlaku selama 24 jam. Jika halaman pratinjau kedaluwarsa, unggah ulang file.

### Backup database

1. Buka bagian `Backup dan pemulihan database`.
2. Tekan `Download backup`.
3. Simpan file `.sqlite` di lokasi privat, misalnya penyimpanan eksternal yang memiliki kontrol akses.
4. Buat backup sebelum impor besar, pengeditan massal, atau pembaruan aplikasi.

File backup memuat informasi akun, hash password, basis pengetahuan, riwayat diagnosis, dan log Admin. Jangan kirimkan file tersebut secara publik.

### Pemulihan database

1. Pastikan file adalah backup `.sqlite` atau `.db` dari SIPINANG.
2. Pada panel pemulihan, pilih file dan baca peringatan bahwa database sekarang akan diganti.
3. Konfirmasi pemulihan. Sistem memeriksa integritas dan struktur database serta membuat snapshot database sebelum pemulihan di folder `instance/backups`.
4. Sesi login diakhiri. Login kembali dengan akun yang terdapat di file backup.

Pemulihan database sebaiknya dilakukan ketika hanya satu Admin menggunakan aplikasi lokal. Setelah restore, periksa data diagnosis, gejala, aturan, akun, dan riwayat. Snapshot sebelum pemulihan disimpan pada perangkat dan belum memiliki fitur untuk dipulihkan dari daftar otomatis; bila diperlukan, gunakan file snapshot itu melalui panel pemulihan.

## Pengujian v5

Jalankan dari PowerShell dalam folder project:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Pengujian mencakup fungsi v4 serta pratinjau/konfirmasi impor, edit dan nonaktifkan data, unduh backup, dan pemulihan database. Tes memakai database sementara; database aplikasi yang sedang dipakai tidak menjadi target tes.

## Teknologi
- Python 3.12+
- Flask
- Flask-Login untuk autentikasi dan sesi login
- Flask-WTF untuk perlindungan CSRF pada formulir
- SQLite untuk akun, basis pengetahuan, dan riwayat
- openpyxl untuk impor basis pengetahuan dari Excel (.xlsx)
- HTML, CSS, dan JavaScript tanpa framework tambahan

## Menjalankan lewat PowerShell

Dari folder proyek, jalankan `.\setup_windows.bat` sekali. Setelah itu, jalankan `.\run_sipinang.bat` atau `.\.venv\Scripts\python.exe app.py`.

## Login pertama kali (Admin)

- Saat database belum memiliki akun Admin, aplikasi otomatis membuat akun Admin pertama.
- Username awal: `admin`.
- Password awal yang kuat dibuat secara acak dan hanya ditampilkan di jendela PowerShell saat pertama kali akun dibuat. **Simpan password tersebut.**
- Setelah login, buka menu akun dan segera ganti password.
- Bila ingin menentukan password pertama secara manual sebelum akun dibuat, set environment variable `SIPINANG_ADMIN_PASSWORD` terlebih dahulu.
- Bila password Admin hilang, jalankan `.\.venv\Scripts\python.exe reset_admin_password.py` dari folder project, lalu ikuti prompt untuk mengatur kata sandi baru (minimal 12 karakter). Jangan menghapus database untuk mereset password.

## Jenis akun dan hak akses

### Admin
- Login menggunakan akun Admin pertama.
- Membuka halaman Kelola Basis Pengetahuan.
- Menambah/mengelola data hama/penyakit, gejala, serta aturan CF.
- Mengimpor data massal dari Excel.
- Mengedit dan mengaktifkan/menonaktifkan basis pengetahuan.
- Mengimpor data melalui pratinjau dan konfirmasi.
- Membuat/memulihkan backup database dan melihat log aktivitas Admin.

### Pengguna
- Mendaftar melalui menu Daftar Pengguna.
- Login untuk melakukan diagnosis.
- Melihat informasi hama/penyakit dan gejala.
- Melihat riwayat diagnosis milik akun sendiri. Riwayat antar pengguna dipisahkan.
- Tidak dapat membuka URL Admin atau mengubah basis pengetahuan.

Pendaftaran publik hanya membuat akun `user`; tidak membuat akun Admin.

## Cara kerja perhitungan Certainty Factor

1. **CF pakar** adalah bobot dukungan hubungan antara satu gejala dan satu diagnosis. Nilainya dimasukkan Admin dari hasil penilaian pakar atau sumber yang sudah diverifikasi; skala mengikuti kuesioner: `0.00`, `0.20`, `0.40`, `0.60`, `0.80`, `1.00`.
2. **CF pengguna** adalah tingkat keyakinan pengguna bahwa gejala benar-benar diamati, dipilih saat diagnosis; mengikuti skala kuesioner: `0.00`, `0.20`, `0.40`, `0.60`, `0.80`, `1.00`.
3. Sistem menghitung nilai dukungan setiap gejala:

   `CF_gejala = CF_pakar × CF_pengguna`

4. Untuk beberapa bukti positif pada satu diagnosis, sistem menggabungkan nilai secara bertahap:

   `CF_combine = CF_lama + CF_baru × (1 − CF_lama)`

5. Setiap diagnosis dihitung secara terpisah dan hasil diurutkan dari nilai CF tertinggi.

**Penting:** nilai persentase merupakan tingkat keyakinan sistem berdasarkan bobot dan gejala yang dimasukkan. Itu bukan probabilitas statistik dan hasil tiap diagnosis tidak harus berjumlah 100%. Nilai dari masing-masing diagnosis juga tidak harus dijumlahkan menjadi 100%.

## Impor basis pengetahuan secara massal

1. Login sebagai Admin.
2. Buka halaman Admin dan unduh `Template Basis Pengetahuan`.
3. Isi sheet `Data_Diagnosis`. Satu baris mewakili satu pasangan diagnosis–gejala mengikuti tabel D2 pada kuesioner. Informasi penanganan, pencegahan, dan sumber diisi sesuai bagian E1.
4. Gunakan kode gejala yang sama untuk satu gejala yang sama meskipun berkaitan dengan beberapa diagnosis.
5. Isi CF pakar hanya dengan salah satu nilai pada skala kuesioner.
6. Simpan sebagai `.xlsx`, lalu unggah melalui halaman Admin.

Impor dilakukan dalam satu transaksi: apabila ada baris yang salah, seluruh impor dibatalkan. Pasangan diagnosis–gejala yang sudah ada akan diperbarui, bukan digandakan.

## Pengujian otomatis

Project v5 menambahkan pengujian dasar menggunakan `unittest` bawaan Python. Jalankan dari folder project:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Pengujian mencakup:
- Kombinasi CF positif sesuai contoh perhitungan.
- Pendaftaran menghasilkan role Pengguna dan role tersebut tidak dapat membuka Admin.
- Admin dapat membuka halaman pengelolaan.
- Hasil diagnosis diurutkan berdasarkan CF tertinggi.
- Riwayat diagnosis dipisahkan per akun.
- Impor workbook lama dan pratinjau/konfirmasi sebelum penyimpanan.
- Edit dan nonaktifkan basis pengetahuan tanpa menghapus data.
- Unduh backup dan pemulihan database.
- Migrasi skema v4 ke v5 tanpa menghilangkan baris lama.

Test menggunakan database sementara tersendiri dan tidak mengubah database aplikasi utama.

## Pembaruan dari SIPINANG v4

1. Hentikan server lama dengan `Ctrl + C`.
2. Buat salinan cadangan folder `instance` dari project lama.
3. Ekstrak project v5 ke folder baru.
4. Salin folder `instance` dari project v4 ke folder project v5 (jangan menimpa file project lain).
5. Jalankan `setup_windows.bat` dan kemudian `run_sipinang.bat` dari folder v5.
6. Buka aplikasi di browser. Login dengan akun lama; migrasi v5 berjalan otomatis dan mempertahankan data yang ada.
7. Periksa login Admin/Pengguna, data pengetahuan, riwayat, status aktif, dan fitur backup.

Jangan menghapus `instance/sipinang.db`, karena file itu berisi akun, data pengetahuan, dan riwayat diagnosis. Simpan juga `instance/secret_key.txt`; kehilangan secret key akan mengakhiri sesi login yang sebelumnya aktif.

## Keamanan dan batas penggunaan

- Password disimpan sebagai hash, bukan teks biasa.
- Halaman Admin dibatasi untuk role `admin`; pendaftaran publik hanya menghasilkan role `user`.
- Formulir POST dilindungi token CSRF. Percobaan login salah dibatasi berdasarkan username dan alamat IP pada jendela waktu 10 menit.
- Cookie sesi menggunakan `HttpOnly` dan `SameSite=Lax`; opsi `Secure` harus diaktifkan saat memakai HTTPS.
- Secret key lokal dibuat dan disimpan di `instance/secret_key.txt`. Jangan membagikan file tersebut atau database aplikasi.
- Aplikasi secara default hanya mendengarkan `127.0.0.1` untuk penggunaan lokal.
- Versi ini belum merupakan deployment internet yang siap produksi. Sebelum dipublikasikan, diperlukan HTTPS, secret key environment yang kuat, server WSGI produksi, backup, pembaruan dependensi, dan audit keamanan tambahan.

## Validitas data

Basis pengetahuan dimulai kosong dengan sengaja. Jangan mengarang nama hama/penyakit, gejala, bobot CF pakar, penanganan, atau sumber. Masukkan hanya data dari wawancara pakar/penyuluh atau sumber ilmiah yang dicatat dan dapat dipertanggungjawabkan.

## Struktur folder

```text
SIPINANG_Web_Project/
├── app.py
├── reset_admin_password.py
├── requirements.txt
├── README.md
├── AUDIT_v5.md
├── TEST_PLAN_V5.md
├── setup_windows.bat
├── run_sipinang.bat
├── tests/
│   └── test_app.py
├── instance/                       # dibuat saat aplikasi pertama dijalankan
│   ├── sipinang.db                 # akun, basis pengetahuan, riwayat
│   ├── secret_key.txt              # secret key lokal
│   ├── import_staging/             # pratinjau Excel sementara
│   └── backups/                    # snapshot sebelum pemulihan
├── static/
│   ├── app.js                      # enhancement UI tanpa framework
│   ├── style.css
│   └── downloads/
│       └── template_basis_pengetahuan_SIPINANG.xlsx
└── templates/
    ├── base.html
    ├── index.html
    ├── login.html
    ├── register.html
    ├── change_password.html
    ├── csrf_error.html
    ├── diagnosis.html
    ├── result.html
    ├── information.html
    ├── history.html
    ├── admin.html
    ├── admin_import_preview.html
    └── 404.html
```
