# Analisis pasar kendaraan bekas AS

**Kelompok 4 · Final Project Data Engineering · Craigslist Vehicles FINAL**

Bagaimana iklan berulang memengaruhi harga yang terlihat di Craigslist? Tim mengolah [Craigslist Cars + Trucks](https://www.kaggle.com/datasets/austinreese/craigslist-carstrucks-data) dan membandingkan tiga cara memilih iklan dari sumber yang sama.

| Hasil pada snapshot 19 Desember 2026 | Nilai |
|---|---:|
| Iklan berdasarkan ID | 295.451 |
| Lolos pemeriksaan harga, tahun model dan odometer | 281.104 (95,14%) |
| Median harga penawaran semua iklan lolos | USD 12.995 |
| Median setelah memilih iklan valid terbaru per VIN terisi | USD 10.990 |
| Baris baru di Bronze saat file identik diproses lagi | 0 |

Perubahan median sebesar USD 2.005 berasal dari seleksi iklan. Sebanyak 115.242 iklan valid tanpa VIN tetap dihitung. Jumlah kendaraan unik belum diketahui.

[Instalasi dan demo](docs/SETUP.md) · [Kontrak data dan model](docs/MODEL.md) · [Bukti uji](docs/VALIDATION.md) · [Naskah presentasi](docs/PRESENTASI.md) · [Pemeriksaan rilis](docs/RELEASE.md)

Perintah di panduan ini dijalankan dari direktori `final/`. Workflow pemeriksaan berada di root repo.

## Lingkungan demo dan instalasi baru

| Komponen | Konfigurasi |
|---|---|
| Docker Compose | craigslist-vehicles-final |
| Airflow | [8082](http://localhost:8082) · DAG medallion_vehicles_v4 |
| PostgreSQL | 5435 pada host, 5432 di jaringan Docker |
| MinIO | [9021](http://localhost:9021) · API 9020 |
| Metabase | [3001](http://localhost:3001) · dashboard V4.2 |

ID DAG dan nama dashboard dipertahankan untuk menelusuri bukti pengujian.

## Menjalankan dari awal (Windows, macOS, Linux)

Perintah di bawah sama untuk semua OS, kecuali yang ditandai per OS. Isinya sama dengan `Start-Final.ps1`, jadi skrip PowerShell hanya pintasan opsional untuk Windows. Penjelasan setiap langkah, pemeriksaan hasil, Metabase, dan dashboard ada di [SETUP.md](docs/SETUP.md).

**1. Ambil kode dan buat `.env`**

```sh
git clone https://github.com/Maman2904/medalion-vehicle-craigslist-carstrucks.git
cd medalion-vehicle-craigslist-carstrucks/final
```

| OS | Perintah |
|---|---|
| Windows (PowerShell) | `Copy-Item .env.example .env` lalu `New-Item -ItemType Directory -Force -Path data,logs,plugins,notebooks` |
| macOS | `cp .env.example .env` lalu `mkdir -p data logs plugins notebooks` |
| Linux | sama seperti macOS, ditambah `sed -i "s/^AIRFLOW_UID=.*/AIRFLOW_UID=$(id -u)/" .env` |

Isi `_AIRFLOW_WWW_USER_PASSWORD`, `MINIO_ACCESS_KEY`, dan `MINIO_SECRET_KEY` (minimal 8 karakter) di `.env`.

**2. Pemeriksaan awal.** Perintah pertama harus menampilkan `linux`, sedangkan dua perintah terakhir harus kosong. Jika ada container atau volume yang muncul, proyek ini sudah terpasang di komputer tersebut. Lihat [SETUP bagian 9](docs/SETUP.md#9-menjalankan-ulang-instalasi-yang-sudah-ada).

```sh
docker info --format "{{.OSType}}"
docker compose config --quiet
docker ps -a --filter "label=com.docker.compose.project=craigslist-vehicles-final" --format "{{.Names}}"
docker volume ls --filter "name=craigslist-vehicles-final_" --quiet
```

**3. Buat volume dan database, lalu jalankan layanan**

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
docker compose up -d --wait --wait-timeout 600 airflow-webserver airflow-worker airflow-scheduler airflow-triggerer minio
docker compose exec -T airflow-scheduler airflow dags list-import-errors
docker compose exec -T airflow-worker python /opt/airflow/project/tests/check_v4_postgres.py
```

**4. Jalankan pipeline.** Buka http://localhost:8082, lalu login dengan `airflow` dan password dari `.env`. Aktifkan `medallion_vehicles_v4`, lalu trigger secara manual. Setelah itu lanjutkan ke [SETUP bagian 6–8](docs/SETUP.md#6-jalankan-pipeline-dan-periksa-hasilnya) untuk pemeriksaan hasil, Metabase, dan dashboard.

Jangan menyalin paket ini ke atas instalasi yang sedang berjalan.

## Alur data

```mermaid
flowchart TD
  K[Kaggle ZIP] --> B[Bronze dan manifest SHA-256]
  B -->|Arsip setelah commit| M[MinIO]
  B --> S[Silver per ID iklan]
  S --> G[Gold fakta dan dimensi]
  G --> Q[Pemeriksaan kualitas]
  Q -->|Jika lulus| V[11 view PostgreSQL]
  S -->|Analisis VIN| V
  V --> D[4 tab Metabase]
```

Airflow menjalankan lima task secara manual dengan satu run aktif. V4 menangani ingestion dan kualitas, V4.1 menambahkan seleksi VIN ke SQL 07, dan V4.2 menyajikan hasil di Metabase. Instalasi baru cukup memakai satu paket ini.

## Meninjau tanpa Docker

Python 3.11 dengan SQLite 3.39+ cukup untuk tes offline. Jalankan dari root repo.

```sh
python tests/release_check.py
```

Tes memakai data sintetis dan simulasi API. Untuk verifikasi PostgreSQL dan dashboard ikuti panduan instalasi. Repo hanya berisi kode dan bukti agregat. Dataset dan volume aplikasi tetap di lingkungan lokal.
