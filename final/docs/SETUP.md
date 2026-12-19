# Panduan penggunaan

## Laptop demo yang sudah berjalan

Pertahankan folder asli, volume dan akun yang telah diuji. Buka http://localhost:8082, http://localhost:9021 dan http://localhost:3001. Di Metabase pilih **Craigslist | Pasar kendaraan bekas AS · V4.2**. Jangan membuat dashboard kedua. Proyek Compose memakai nama tetap craigslist-vehicles-final. Folder baru dengan nama proyek sama dapat mengubah mount container yang sedang berjalan.

Dari proyek aktif jalankan pemeriksaan tanpa mengunduh ulang.

```powershell
docker compose -p craigslist-vehicles-final ps -a
.\Check-Final.ps1
```

Jangan gunakan down -v. Jika sebelumnya dihentikan dengan stop, jalankan docker compose -p craigslist-vehicles-final start dari folder asal. Jika kredensial Kaggle dirotasi, perbarui .env dan buat ulang worker dari folder asal sebelum run berikutnya, saat tidak ada task aktif.

## Instalasi baru di mesin terpisah

Start-Final.ps1 khusus instalasi pertama. Skrip memeriksa konflik lalu membuat tiga volume eksternal. Jika sudah ada volume atau container FINAL, skrip berhenti. Jangan menghapus volume agar lolos pemeriksaan. Jika instalasi baru terputus, periksa status dan log terlebih dahulu. Untuk proyek lengkap yang hanya dihentikan gunakan docker compose start. Untuk demo hasil recovery gunakan folder recovery semula.

Gunakan Docker Desktop Linux containers, Compose dengan up --wait, PowerShell, koneksi internet dan ruang untuk ZIP sementara, arsip serta PostgreSQL. Periksa nama proyek dan port sebelum mulai.

```powershell
docker compose ls -a
.\Preflight-Final.ps1
Get-NetTCPConnection -State Listen -LocalPort 5435,8082,9020,9021,3001 -ErrorAction SilentlyContinue
if (!(Test-Path .env)) { Copy-Item .env.example .env }
notepad .env
```

Isi password admin Airflow dan kedua nilai MinIO (secret minimal 8 karakter). Gunakan pasangan Kaggle legacy jika akses publik gagal. Isi hanya di .env lokal. PostgreSQL internal menggunakan kredensial demo bawaan. Konfigurasi ini untuk laptop lokal, termasuk H2 Metabase dan Airflow tanpa Fernet. Jangan mengekspos layanan ke internet.

```powershell
.\Start-Final.ps1
```

Periksa PASS tes sementara dan daftar import error kosong. airflow-init Exited (0) normal. Buka Airflow di port 8082, aktifkan medallion_vehicles_v4 dan trigger manual. Tunggu kelima task sukses. Jalankan Check-Final.ps1 setelah setiap run. Ulangi dengan file identik untuk memeriksa batch. Periksa raw-archive di konsol MinIO 9021 jika aktif. API MinIO host 9020. PostgreSQL host 5435.

## Metabase

Setelah mart terbentuk, buat role pembaca. Di instalasi yang sudah berjalan jangan mengganti password tanpa memperbarui koneksi terkait.

```powershell
Get-Content -Raw .\sql\09_metabase_reader.sql | docker compose -p craigslist-vehicles-final exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1
docker compose -p craigslist-vehicles-final exec postgres psql -U airflow -d medallion_vehicles
```

Di psql masukkan perintah berikut, lalu ketik password unik dua kali saat diminta.

```text
\password metabase_reader
\q
```

Kembali ke PowerShell.

```powershell
Get-Content -Raw .\tests\verify_mart.sql | docker compose -p craigslist-vehicles-final exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1
docker compose -p craigslist-vehicles-final up -d metabase
docker compose -p craigslist-vehicles-final logs --tail 40 metabase
```

Buka http://localhost:3001 setelah inisialisasi. Buat admin lokal dan satu koneksi PostgreSQL bernama **Medallion Vehicles**, host postgres, port 5432, database medallion_vehicles, pengguna metabase_reader. Batasi sinkronisasi ke skema mart. Pastikan 11 view terbaca. Jalankan dari root.

```powershell
.\dashboard\Install.ps1
```

Installer memakai image Airflow yang tersedia dan API Metabase lokal. Versi final dapat bekerja tanpa dashboard V3. Gunakan akun yang dapat menyimpan di koleksi utama. Installer khusus snapshot demo memeriksa 27 kueri dan menghentikan pembuatan jika hasil acuan berubah. Jika data Kaggle berganti, gunakan arsip yang sesuai di lingkungan terpisah untuk reproduksi atau perbarui periode dan hasil acuan setelah audit. Loader standar mengambil Kaggle terkini. Simpan dashboard/private secara lokal agar proses bisa dilanjutkan. Kegagalan API dapat menyisakan kartu parsial. Hindari menjalankan installer dari beberapa folder.
