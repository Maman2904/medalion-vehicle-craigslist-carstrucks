# Panduan instalasi

Panduan ini memasang proyek **dari awal** di komputer mana pun: **Windows, macOS, atau Linux**.
Semua perintah memakai `docker` dan `docker compose`, jadi perintahnya sama di PowerShell,
Terminal macOS, maupun bash/zsh di Linux. Bila ada perbedaan antar-OS, perintahnya ditulis terpisah.

Jalankan semua perintah dari folder `final/`. File `docker-compose.yaml` sudah menetapkan nama proyek
`craigslist-vehicles-final`, jadi opsi `-p` tidak perlu ditulis.

Skrip `Preflight-Final.ps1`, `Start-Final.ps1`, `Check-Final.ps1`, dan `dashboard\Install.ps1`
adalah pintasan opsional untuk Windows. Isinya sama dengan perintah di panduan ini, jadi tidak wajib dipakai.

Komputer yang sudah punya instalasi berjalan tidak perlu mengikuti panduan ini dari awal. Lihat
[Menjalankan ulang instalasi yang sudah ada](#9-menjalankan-ulang-instalasi-yang-sudah-ada).

| Layanan | Alamat di host |
|---|---|
| Airflow | http://localhost:8082 · DAG `medallion_vehicles_v4` |
| MinIO konsol / API | http://localhost:9021 · API 9020 |
| Metabase | http://localhost:3001 · dashboard V4.2 |
| PostgreSQL | `localhost:5435` (di jaringan Docker `postgres:5432`) |

## 1. Prasyarat

- **Windows / macOS:** Docker Desktop. Di Windows, gunakan mode **Linux containers**.
- **Linux:** Docker Engine dan plugin Compose. Agar akun biasa bisa menjalankan `docker` tanpa `sudo`,
  jalankan `sudo usermod -aG docker $USER`, lalu logout dan login lagi.
- Docker Compose yang mendukung `up --wait`. Cek dengan `docker compose version`.
- Git, koneksi internet, dan ruang disk untuk image, ZIP sementara, arsip MinIO, serta data PostgreSQL.
- Docker mendapat minimal 4 GB RAM, 2 CPU, dan 10 GB ruang kosong.

## 2. Ambil kode dan buat `.env`

```sh
git clone https://github.com/Maman2904/medalion-vehicle-craigslist-carstrucks.git
cd medalion-vehicle-craigslist-carstrucks/final
```

| OS | Perintah |
|---|---|
| Windows (PowerShell) | `Copy-Item .env.example .env` |
| macOS / Linux | `cp .env.example .env` |

Buka `.env` dengan editor apa saja, lalu isi nilai berikut:

- `_AIRFLOW_WWW_USER_PASSWORD`: password admin Airflow (username `airflow`).
- `MINIO_ACCESS_KEY` dan `MINIO_SECRET_KEY`: secret minimal 8 karakter.
- `KAGGLE_USERNAME` dan `KAGGLE_KEY`: boleh kosong. Isi dengan pasangan Kaggle legacy hanya jika unduhan publik gagal.

**Khusus Linux:** ganti `AIRFLOW_UID=50000` dengan UID akun Anda. Tanpa langkah ini, Airflow tidak bisa
menulis ke folder `data/`:

```sh
sed -i "s/^AIRFLOW_UID=.*/AIRFLOW_UID=$(id -u)/" .env
```

Di Windows dan macOS, biarkan `AIRFLOW_UID=50000`.

Isi kredensial hanya di `.env` lokal. PostgreSQL internal memakai kredensial demo bawaan.
Konfigurasi ini khusus laptop lokal, termasuk Metabase dengan H2 dan Airflow tanpa Fernet.
Jangan mengekspos layanan ke internet.

## 3. Pemeriksaan awal

Perintah pertama harus menampilkan `linux`, perintah kedua tidak boleh error, dan perintah ketiga serta
keempat harus **kosong**:

```sh
docker info --format "{{.OSType}}"
docker compose config --quiet
docker ps -a --filter "label=com.docker.compose.project=craigslist-vehicles-final" --format "{{.Names}}"
docker volume ls --filter "name=craigslist-vehicles-final_" --quiet
```

Port 5435, 8082, 9020, 9021, dan 3001 juga harus kosong. Perintah berikut tidak boleh menampilkan apa pun:

| OS | Perintah |
|---|---|
| Windows (PowerShell) | `Get-NetTCPConnection -State Listen -LocalPort 5435,8082,9020,9021,3001 -ErrorAction SilentlyContinue` |
| macOS / Linux | `lsof -nP -iTCP -sTCP:LISTEN \| grep -E ':(5435\|8082\|9020\|9021\|3001) '` |

Jika ada container, volume, atau port yang muncul, berarti proyek ini sudah pernah dipasang di komputer
tersebut. Hentikan instalasi baru dan lihat [bagian 9](#9-menjalankan-ulang-instalasi-yang-sudah-ada).
Jangan menghapus volume hanya agar pemeriksaan ini lolos.

## 4. Siapkan folder, volume, dan database

| OS | Perintah |
|---|---|
| Windows (PowerShell) | `New-Item -ItemType Directory -Force -Path data,logs,plugins,notebooks` |
| macOS / Linux | `mkdir -p data logs plugins notebooks` |

Lanjutkan dengan perintah berikut, yang sama di semua OS. Jalankan berurutan dan berhenti bila ada yang gagal.

```sh
docker volume create craigslist-vehicles-final_postgres-db-volume
docker volume create craigslist-vehicles-final_minio-data-volume
docker volume create craigslist-vehicles-final_metabase-data-volume
docker compose up -d --wait --wait-timeout 180 postgres redis
docker compose exec -T postgres createdb -U airflow medallion_vehicles
docker compose cp sql postgres:/tmp/sql
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -f /tmp/sql/01_create_schemas.sql
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -f /tmp/sql/02_create_bronze.sql
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -f /tmp/sql/03_create_silver.sql
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -f /tmp/sql/05_create_gold.sql
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -f /tmp/sql/08_create_ingestion_manifest.sql
```

`docker compose cp` menyalin folder `sql/` ke container, sehingga cara menjalankan SQL sama di semua OS.
SQL 04, 06, dan 07 dijalankan oleh DAG. SQL 09 dijalankan di bagian 7.

## 5. Jalankan Airflow dan MinIO

```sh
docker compose up -d --wait --wait-timeout 600 airflow-webserver airflow-worker airflow-scheduler airflow-triggerer minio
docker compose exec -T airflow-scheduler airflow dags list-import-errors
docker compose exec -T airflow-worker python /opt/airflow/project/tests/check_v4_postgres.py
```

Daftar import error harus kosong (`No data found`), dan tes sementara harus berakhir dengan PASS.
Status `airflow-init Exited (0)` itu normal.

## 6. Jalankan pipeline dan periksa hasilnya

1. Buka http://localhost:8082, lalu login dengan `airflow` dan password dari `.env`.
2. Aktifkan DAG `medallion_vehicles_v4`, lalu trigger secara manual.
3. Tunggu kelima task sukses.

Setelah setiap run, jalankan pemeriksaan berikut. Isinya sama dengan `Check-Final.ps1`.

```sh
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -c "SELECT file_sha256, batch_id, row_count, loaded_at FROM bronze.ingestion_manifest ORDER BY loaded_at" -c "SELECT (SELECT count(*) FROM bronze.craigslist_vehicles) AS bronze, (SELECT count(*) FROM silver.vehicles_clean) AS silver, (SELECT count(*) FROM gold.fact_vehicle_listings) AS gold, (SELECT count(*) FROM bronze.ingestion_manifest) AS snapshots"
docker compose exec -T airflow-worker python -c "from airflow.providers.postgres.hooks.postgres import PostgresHook; from scripts.quality import validate; print(validate(PostgresHook(postgres_conn_id='vehicles_postgres').get_conn().cursor()))"
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -c "SELECT count(*) AS repeated_vin_groups, coalesce(sum(n-1),0) AS extra_listings FROM (SELECT upper(trim(vin)), count(*) AS n FROM silver.vehicles_clean WHERE nullif(trim(vin),'') IS NOT NULL GROUP BY 1 HAVING count(*)>1) v" -c "SELECT * FROM mart.vw_vehicle_kpi" -c "SELECT * FROM mart.vw_price_month ORDER BY month_utc LIMIT 12" -c "SELECT * FROM mart.vw_price_age ORDER BY age_years LIMIT 10" -c "SELECT * FROM mart.vw_state_brand WHERE brand_rank=1 ORDER BY state LIMIT 10" -c "SELECT 1 / CASE WHEN (SELECT SUM(listings) FROM mart.vw_price_month) = (SELECT clean_listings FROM mart.vw_vehicle_kpi) THEN 1 ELSE 0 END AS monthly_reconciled"
```

Untuk menguji idempotensi, trigger DAG lagi dengan file yang sama. Jumlah baris Bronze tidak boleh bertambah.
Arsip mentah bisa dilihat di bucket `raw-archive` pada konsol MinIO (http://localhost:9021).

## 7. Metabase

Setelah mart terbentuk, buat role pembaca. Perintah kedua membuka `psql` secara interaktif.

```sh
docker compose cp sql/09_metabase_reader.sql postgres:/tmp/09_metabase_reader.sql
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -f /tmp/09_metabase_reader.sql
docker compose exec postgres psql -U airflow -d medallion_vehicles
```

Di dalam `psql`, ketik perintah berikut. Masukkan password unik dua kali saat diminta, lalu keluar:

```text
\password metabase_reader
\q
```

Verifikasi mart, lalu nyalakan Metabase:

```sh
docker compose cp tests/verify_mart.sql postgres:/tmp/verify_mart.sql
docker compose exec -T postgres psql -U airflow -d medallion_vehicles -v ON_ERROR_STOP=1 -f /tmp/verify_mart.sql
docker compose up -d metabase
docker compose logs --tail 40 metabase
```

Setelah inisialisasi selesai, buka http://localhost:3001, lalu:

1. Buat admin lokal.
2. Tambahkan satu koneksi PostgreSQL bernama **Medallion Vehicles**: host `postgres`, port `5432`,
   database `medallion_vehicles`, user `metabase_reader`, dengan password dari langkah di atas.
3. Batasi sinkronisasi ke skema `mart` dan pastikan 11 view terbaca.

## 8. Pasang dashboard

Buat folder state installer terlebih dahulu:

| OS | Perintah |
|---|---|
| Windows (PowerShell) | `New-Item -ItemType Directory -Force -Path dashboard\private` |
| macOS / Linux | `mkdir -p dashboard/private` |

Lalu jalankan installer. Isinya sama dengan `dashboard\Install.ps1`.

**Windows (PowerShell)**

```powershell
docker run --rm -it --network container:craigslist-vehicles-final-metabase-1 --cap-drop ALL --security-opt no-new-privileges --mount "type=bind,source=${PWD}\dashboard,target=/app41,readonly" --mount "type=bind,source=${PWD}\dashboard\private,target=/private" --entrypoint python apache/airflow:2.8.1 -B /app41/install.py install
```

**macOS / Linux**

```bash
docker run --rm -it --network container:craigslist-vehicles-final-metabase-1 --cap-drop ALL --security-opt no-new-privileges --user "$(id -u):0" --mount "type=bind,source=$(pwd)/dashboard,target=/app41,readonly" --mount "type=bind,source=$(pwd)/dashboard/private,target=/private" --entrypoint python apache/airflow:2.8.1 -B /app41/install.py install
```

Masukkan email dan password admin Metabase saat diminta. Gunakan akun yang dapat menyimpan di koleksi utama.
Installer memeriksa 27 kueri dan berhenti bila angka berbeda dari snapshot demo. Setelah selesai, ID dashboard
tersimpan di `dashboard/private/dashboard.json`, lalu buka `http://localhost:3001/dashboard/<id>`. Pilih dashboard
**Craigslist | Pasar kendaraan bekas AS · V4.2**, dan jangan membuat dashboard kedua.

Catatan installer:

- Simpan `dashboard/private` secara lokal agar proses bisa dilanjutkan bila terputus. Kegagalan API dapat menyisakan kartu parsial.
- Hindari menjalankan installer dari beberapa folder.
- Loader standar mengambil data Kaggle terkini. Jika datanya berganti, audit dulu, lalu perbarui periode dan hasil acuan.

## 9. Menjalankan ulang instalasi yang sudah ada

Bagian ini hanya untuk komputer yang sudah menjalankan langkah di atas, misalnya laptop demo.

- Pertahankan folder asli, volume, dan akun yang telah diuji. Jalankan semua perintah dari folder asal.
  Folder lain dengan nama proyek yang sama dapat mengubah mount container yang sedang berjalan.
- Cek status dengan `docker compose ps -a`, lalu jalankan pemeriksaan di bagian 6 tanpa mengunduh ulang.
- Jika sebelumnya dihentikan dengan `docker compose stop`, nyalakan lagi dengan `docker compose start`.
- Jika kredensial Kaggle dirotasi, perbarui `.env`, lalu buat ulang worker dengan
  `docker compose up -d --force-recreate airflow-worker` saat tidak ada task aktif.
- Jika instalasi baru terputus, periksa status dan log terlebih dahulu (`docker compose logs --tail 100 <layanan>`),
  lalu lanjutkan dari langkah yang gagal.
- **Jangan** menjalankan `docker compose down -v`, karena data PostgreSQL, MinIO, dan dashboard Metabase akan terhapus.
