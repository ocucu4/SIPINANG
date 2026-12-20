# SIPINANG v5 — Checklist pengujian manual

Lakukan setelah dependensi berhasil dipasang dan database lama disalin ke project v5.

## A. Persiapan aman

- [ ] Simpan salinan folder `instance` v4 di lokasi terpisah.
- [ ] Buka project v5, jalankan `setup_windows.bat`, lalu `run_sipinang.bat`.
- [ ] Login sebagai Admin dan pastikan data/riwayat lama masih terlihat.
- [ ] Unduh satu backup sebelum mengubah data apa pun.

## B. Pengelolaan basis pengetahuan

Gunakan data yang sudah tervalidasi. Jangan memasukkan contoh fiktif ke basis data operasional.

- [ ] Edit salah satu data hama/penyakit dan simpan perubahan.
- [ ] Edit salah satu gejala dan simpan perubahan.
- [ ] Edit bobot CF, catatan pakar, dan sumber pada satu aturan yang memang sudah diperiksa.
- [ ] Nonaktifkan satu aturan yang tidak akan dipakai; pastikan status berubah menjadi Nonaktif.
- [ ] Pastikan data nonaktif tidak lagi dihitung pada diagnosis, tetapi masih tampak di halaman Admin.
- [ ] Aktifkan kembali aturan tersebut dan pastikan tampil Aktif.
- [ ] Pastikan setiap perubahan muncul di tabel Aktivitas Admin terbaru.

## C. Impor Excel

- [ ] Unduh template SIPINANG.
- [ ] Siapkan file dari data hasil wawancara yang sudah divalidasi.
- [ ] Unggah dan periksa pratinjau.
- [ ] Pastikan database belum berubah sebelum tombol konfirmasi ditekan.
- [ ] Batalkan pratinjau dan pastikan tidak ada data yang tersimpan.
- [ ] Unggah ulang, periksa pratinjau, lalu konfirmasi.
- [ ] Pastikan data masuk satu kali dan tidak menggandakan pasangan diagnosis–gejala.
- [ ] Coba satu file dengan bobot CF tidak sesuai skala, misalnya 0,70; pastikan impor ditolak.

## D. Backup dan pemulihan

Lakukan pemulihan hanya pada salinan database uji, bukan database operasional utama.

- [ ] Unduh file backup `.sqlite`.
- [ ] Pastikan file tersimpan dan tidak dibagikan ke pihak lain.
- [ ] Siapkan salinan project/database uji yang terpisah.
- [ ] Tambahkan satu perubahan pada database uji setelah membuat backup.
- [ ] Pulihkan backup ke database uji.
- [ ] Pastikan perubahan setelah backup tidak ada dan akun/data/riwayat yang ada saat backup kembali.
- [ ] Pastikan Admin diminta login ulang.
- [ ] Periksa folder `instance/backups` untuk snapshot sebelum pemulihan.

## E. Regresi otomatis

Jalankan dari PowerShell pada folder project:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Semua tes harus berstatus `ok`. Bila ada `FAIL` atau `ERROR`, simpan seluruh keluaran terminal dan jangan lanjut ke publikasi sampai diperbaiki.

## F. Batas pengujian

- Basis pengetahuan harus menggunakan data pakar/sumber yang dapat dipertanggungjawabkan.
- Persentase CF adalah tingkat keyakinan sistem, bukan probabilitas statistik.
- Uji restore pada database uji terlebih dahulu.
- Pengujian lokal belum menggantikan audit keamanan sebelum publikasi internet.
