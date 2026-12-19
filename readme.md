# Pipeline Analitik Pasar Mobil Bekas (`medallion_vehicles`)

End-to-end Data Engineering pipeline berbasis **Medallion Architecture (Bronze → Silver → Gold)** untuk mengolah dataset **Craigslist Cars+Trucks** dari Kaggle ke dalam PostgreSQL Data Warehouse (Star Schema), mengarsipkan data mentah ke MinIO, mengorkestrasi dengan **Apache Airflow**, serta menyajikan visualisasi interaktif menggunakan **Metabase**.

---

## Arsitektur Pipeline

```text
Kaggle REST API (austinreese/craigslist-carstrucks-data)
        │
        ▼  [1. ingest_bronze.py]
   ┌────────────────────────────────────────┐
   │  Streaming Download + Extract (Temp)   │
   │  - Chunking (25.000 baris)             │
   │  - PostgreSQL COPY FROM STDIN          │
   │  - Staging -> Full Refresh atomik      │
   └───────────┬──────────────────┬─────────┘
               │                  │
               ▼                  ▼
    PostgreSQL (Bronze)       MinIO Object Storage
  bronze.craigslist_vehicles  raw-archive/craigslist_vehicles/
               │              ingestion_date=YYYY-MM-DD/batch_id=.../
               ▼  [2. transform_silver.py]
    PostgreSQL (Silver)
   silver.vehicles_clean
   - Hard-reject (id, url, posting_date)
   - Safe parsing regex (price, year, odometer, lat/long, dates)
   - Soft quality flags + is_duplicate_vin
   - TRUNCATE + INSERT atomik
               │
               ▼  [3. sql/05_create_gold.sql -> build_gold.py]
    PostgreSQL (Gold - Star Schema)
   - gold.dim_vehicle
   - gold.dim_location
   - gold.dim_date
   - gold.fact_listing (filter valid & non-duplicate VIN)
               │
               ▼  [4. quality_check.py]
     Data Quality Checks (Fail-fast)
               │
               ▼  [5. sql/06_create_data_marts.sql]
     Gold Data Mart Views (Dashboard Ready)
   - gold.mart_executive_kpi
   - gold.mart_price_trend
   - gold.mart_depreciation
   - gold.mart_popular_by_region
               │
               ▼  [Metabase BI Dashboard :3000]
   Dashboard Interaktif: "Analitik Pasar Mobil Bekas"
   - 4 KPI Scorecard + Global Filters (Manufacturer, State, Condition)
   - Tren Harga Bulanan, Top 10 Merek, Kurva Depresiasi, Peta US
```

---

## Tech Stack

* **Sumber Data:** Kaggle Dataset (`austinreese/craigslist-carstrucks-data`) via Kaggle REST API
* **Bahasa & Library:** Python 3, Pandas, SQLAlchemy, psycopg2, python-dotenv, MinIO SDK
* **Data Warehouse:** PostgreSQL (`medallion_vehicles`)
* **Object Storage (Raw Archive):** MinIO (`raw-archive` bucket)
* **Orkestrasi:** Apache Airflow 2.8.1 (Docker Compose + CeleryExecutor + Redis)
* **Business Intelligence:** Metabase (Docker container, port `3000`)
* **Timezone Standar:** `Asia/Jakarta` (WIB)

---

## Struktur Proyek

```text
medallion_vehicles/
├── dags/
│   └── craigslist_medallion_dag_v2.py  # Airflow DAG (Bronze -> Silver -> Gold -> DQC)
├── scripts_v2/
│   ├── validate_source.py              # Pre-flight validation & profiling CSV (opsional)
│   ├── archive_to_minio.py             # Upload & verifikasi raw CSV (SHA-256) ke MinIO
│   ├── ingest_bronze.py                # Streaming ingest Kaggle -> Bronze + archive MinIO
│   ├── transform_silver.py             # Transformasi Bronze -> Silver (full refresh atomik)
│   ├── build_gold.py                   # Build Star Schema di schema gold
│   └── quality_check.py                # Validasi kualitas data di layer Gold (fail-fast)
├── sql_v2/
│   ├── 04_transform_silver.sql         # Versi SQL murni transformasi Silver
│   ├── 05_create_gold.sql              # DDL Pembuatan Schema & Tabel Star Schema (Gold)
│   └── 06_create_data_marts.sql        # Definisi VIEW Data Mart untuk Dashboard
├── metabase-data/                      # Persistent volume untuk dashboard Metabase
├── docker-compose.yml                  # Stack Airflow, Postgres, Redis, MinIO, Metabase
├── .env                                # Environment variables lokal (jangan di-commit)
└── README.md
```

---

## Konfigurasi Environment (`.env` & `docker-compose.yml`)

### 1. File `.env` (Root Proyek)

```env
# Kaggle Credentials
KAGGLE_USERNAME=your_kaggle_username
KAGGLE_KEY=your_kaggle_key

# PostgreSQL (Lokal: 127.0.0.1:5433 | Dalam Docker: postgres:5432)
PGHOST=127.0.0.1
PGPORT=5433
PGDATABASE=medallion_vehicles
PGUSER=airflow
PGPASSWORD=airflow

# MinIO Object Storage (Lokal: localhost:9000 | Dalam Docker: minio:9000)
ENABLE_MINIO_ARCHIVE=true
MINIO_ENDPOINT=localhost:9000
MINIO_ACCESS_KEY=your_minio_access_key
MINIO_SECRET_KEY=your_minio_secret_key
MINIO_BUCKET=raw-archive
MINIO_SECURE=false

# Logging
LOG_LEVEL=INFO
```

### 2. Volume & Environment Wajib di `docker-compose.yml` (Airflow)
Agar container Airflow (`airflow-webserver`, `airflow-scheduler`, `airflow-worker`) bisa mengimpor modul `scripts_v2` dan terkoneksi ke PostgreSQL, pastikan bagian **`x-airflow-common:`** memiliki baris berikut:

```yaml
  environment: &airflow-common-env
    # ... konfigurasi Airflow bawaan ...
    PGHOST: postgres
    PGPORT: "5432"
    PGDATABASE: medallion_vehicles
    PGUSER: airflow
    PGPASSWORD: airflow

  volumes:
    - ${AIRFLOW_PROJ_DIR:-.}/dags:/opt/airflow/dags
    - ${AIRFLOW_PROJ_DIR:-.}/logs:/opt/airflow/logs
    - ${AIRFLOW_PROJ_DIR:-.}/config:/opt/airflow/config
    - ${AIRFLOW_PROJ_DIR:-.}/plugins:/opt/airflow/plugins
    - ${AIRFLOW_PROJ_DIR:-.}/sql:/opt/airflow/project/sql
    - ${AIRFLOW_PROJ_DIR:-.}/sql_v2:/opt/airflow/sql_v2
    - ${AIRFLOW_PROJ_DIR:-.}/data:/opt/airflow/data
    - ${AIRFLOW_PROJ_DIR:-.}/scripts_v2:/opt/airflow/scripts_v2
```

---

## DDL Star Schema Gold (`sql_v2/05_create_gold.sql`)

**Wajib dijalankan sekali di awal** (sebelum menjalankan `build_gold.py`) agar tabel dimensi dan fakta sudah tersedia di PostgreSQL:

```sql
CREATE SCHEMA IF NOT EXISTS gold;

-- 1. Dimensi Kendaraan
CREATE TABLE IF NOT EXISTS gold.dim_vehicle (
    vehicle_key       BIGSERIAL PRIMARY KEY,
    manufacturer      TEXT,
    model             TEXT,
    model_year        INT NOT NULL,
    condition         TEXT,
    cylinders         TEXT,
    fuel              TEXT,
    transmission      TEXT,
    drive             TEXT,
    size              TEXT,
    vehicle_type      TEXT,
    paint_color       TEXT,
    title_status      TEXT,
    CONSTRAINT uq_dim_vehicle UNIQUE (
        manufacturer, model, model_year, condition, cylinders,
        fuel, transmission, drive, size, vehicle_type, paint_color, title_status
    )
);

-- 2. Dimensi Lokasi
CREATE TABLE IF NOT EXISTS gold.dim_location (
    location_key      BIGSERIAL PRIMARY KEY,
    state             TEXT,
    region            TEXT,
    region_url        TEXT,
    latitude          DOUBLE PRECISION,
    longitude         DOUBLE PRECISION,
    CONSTRAINT uq_dim_location UNIQUE (state, region, latitude, longitude)
);

-- 3. Dimensi Tanggal (Posting Date)
CREATE TABLE IF NOT EXISTS gold.dim_date (
    date_key          INT PRIMARY KEY,          -- Format: YYYYMMDD
    full_date         DATE NOT NULL UNIQUE,
    posting_year      INT NOT NULL,
    posting_month     INT NOT NULL,
    posting_day       INT NOT NULL,
    year_month        TEXT NOT NULL,            -- Format: YYYY-MM
    day_of_week       INT NOT NULL,
    is_weekend        BOOLEAN NOT NULL
);

-- 4. Tabel Fakta Listing
CREATE TABLE IF NOT EXISTS gold.fact_listing (
    listing_id        BIGINT PRIMARY KEY,       -- ID asli dari Craigslist
    vehicle_key       BIGINT NOT NULL REFERENCES gold.dim_vehicle(vehicle_key) ON DELETE CASCADE,
    location_key      BIGINT NOT NULL REFERENCES gold.dim_location(location_key) ON DELETE CASCADE,
    date_key          INT NOT NULL REFERENCES gold.dim_date(date_key) ON DELETE CASCADE,
    vin               TEXT,
    url               TEXT,
    price             NUMERIC(12, 2) NOT NULL CHECK (price > 0),
    odometer          DOUBLE PRECISION NOT NULL CHECK (odometer >= 0),
    vehicle_age_years INT,
    posting_date      TIMESTAMPTZ,
    created_at        TIMESTAMPTZ DEFAULT NOW()
);

-- Index untuk mempercepat query Data Mart & filter Metabase
CREATE INDEX IF NOT EXISTS idx_fact_vehicle_key  ON gold.fact_listing (vehicle_key);
CREATE INDEX IF NOT EXISTS idx_fact_location_key ON gold.fact_listing (location_key);
CREATE INDEX IF NOT EXISTS idx_fact_date_key     ON gold.fact_listing (date_key);
```

---

## Cara Menjalankan

### 1. Jalankan Infrastructure (Docker Compose)
```powershell
docker compose up -d
```
Pastikan service `postgres`, `redis`, `minio`, `airflow-webserver`, `airflow-scheduler`, `airflow-worker`, dan `metabase` berstatus **Running / Healthy**.

Jika database `medallion_vehicles` belum ada di PostgreSQL:
```powershell
docker compose exec postgres psql -U airflow -c "CREATE DATABASE medallion_vehicles;"
```

### 2. Eksekusi Manual per Tahap (Lokal)
```powershell
# 1. Ingest Kaggle -> Bronze (+ archive otomatis ke MinIO)
python .\scripts_v2\ingest_bronze.py

# 2. Transformasi Bronze -> Silver (Full Refresh atomik)
python .\scripts_v2\transform_silver.py

# 3. Buat Tabel Star Schema Gold (wajib sekali di awal sebelum build_gold.py)
Get-Content .\sql_v2\05_create_gold.sql | docker compose exec -T postgres psql -U airflow -d medallion_vehicles

# 4. Build / Isi Star Schema (Gold)
python .\scripts_v2\build_gold.py

# 5. Jalankan Data Quality Check
python .\scripts_v2\quality_check.py

# 6. Pasang VIEW Data Mart untuk Dashboard
Get-Content .\sql_v2\06_create_data_marts.sql | docker compose exec -T postgres psql -U airflow -d medallion_vehicles
```

### 3. Orkestrasi Otomatis via Apache Airflow
1. Buka UI Airflow di **`http://localhost:8080`**.
2. Cari DAG **`craigslist_medallion_pipeline`**.
3. Aktifkan toggle (**Unpause**), lalu klik **Trigger DAG**.
4. Urutan eksekusi:
   ```text
   ingest_bronze >> transform_silver >> build_gold >> quality_check
   ```

> **Catatan Python 3.8 di Airflow 2.8.1:** Modul bawaan `zoneinfo` baru tersedia di Python 3.9+. Pastikan skrip di `scripts_v2/` menggunakan fallback berikut:
> ```python
> try:
>     from zoneinfo import ZoneInfo
> except ImportError:
>     import pytz
>     ZoneInfo = pytz.timezone
> ```

---

## Aturan Transformasi & Kualitas Data

### Silver Layer (`silver.vehicles_clean`)
* **Hard Reject (Dibuang):** `id` kosong/bukan angka, `url` kosong, `posting_date` kosong atau tidak sesuai format tanggal.
* **Safe Parsing:** Parsing numerik dan tanggal menggunakan validasi regex agar satu baris rusak tidak menggagalkan seluruh transaksi.
* **Validasi Koordinat:** `latitude` dibatasi `-90` s.d. `90`, `longitude` dibatasi `-180` s.d. `180`.
* **Soft Quality Flags:**
  * `is_valid_price`: `price > 0` dan `price < 1.000.000`
  * `is_valid_year`: `year` antara `1886` dan `tahun saat ini + 1`
  * `is_valid_odometer`: `odometer >= 0` dan `odometer < 1.000.000`
  * `is_duplicate_vin`: menandai duplikat VIN (`FALSE` hanya untuk listing terbaru per VIN)

### Gold Layer (Star Schema)
Hanya memasukkan baris dari Silver yang memenuhi:
```sql
WHERE is_valid_price = TRUE
  AND is_valid_year = TRUE
  AND is_valid_odometer = TRUE
  AND is_duplicate_vin = FALSE
```
Terdiri dari tabel dimensi (`dim_vehicle`, `dim_location`, `dim_date`) dan fakta (`fact_listing`).

### Data Quality Check (`quality_check.py`)
* Seluruh tabel `gold.fact_listing` dan `gold.dim_*` tidak boleh kosong (`COUNT(*) > 0`).
* Tidak boleh ada nilai `NULL` pada foreign key dan metrik utama (`price`, `model_year`).
* Tidak boleh ada harga `<= 0` atau odometer `< 0`.
* Tidak boleh ada duplikat `listing_id` di `gold.fact_listing`.

---

## Data Mart Siap Pakai (Dashboard)

Semua Data Mart berbentuk **`VIEW`** di schema `gold`, sehingga otomatis ter-update setiap kali `build_gold.py` selesai dijalankan.

| View Name | Kegunaan Dashboard |
|---|---|
| `gold.mart_executive_kpi` | Scorecard / Big Number (total listing valid, rata-rata & median harga, jumlah merek & state) |
| `gold.mart_price_trend` | Tren harga rata-rata, median, dan volume iklan per bulan (`year_month`) |
| `gold.mart_depreciation` | Kurva depresiasi harga berdasarkan umur mobil (`vehicle_age_years`) dan rentang odometer |
| `gold.mart_popular_by_region` | Distribusi & merek terpopuler per wilayah (`state`, `region`, lengkap dengan koordinat) |

---

## Dashboard Analitik (Metabase)

Akses dashboard di **`http://localhost:3000`** setelah container `metabase` berjalan.

### Koneksi Database
* **Database type:** PostgreSQL
* **Host:** `postgres` *(nama service Docker)*
* **Port:** `5432`
* **Database name:** `medallion_vehicles`
* **Username / Password:** `airflow` / `airflow`
* **Schemas:** Only these → `gold`

### Komponen Dashboard (`Analitik Pasar Mobil Bekas`)
* **Global Filter Bar:** `Manufacturer`, `State`, dan `Condition` (terhubung ke seluruh chart relevan).
* **KPI Scorecards (Baris 1):** Total Listing Valid (`200.029`), Overall Avg Price (`$15,640.82`), Overall Median Price (`$10,990`), Total Manufacturers (`42`).
* **Tren Harga Bulanan (Line Chart):** Sumbu X `year_month`, sumbu Y `Average of avg_price`.
* **Top 10 Merek Terpopuler (Row Chart):** `Sum of total_listings` berdasarkan `manufacturer` (diurutkan menurun, limit 10).
* **Kurva Depresiasi Harga (Line Chart):** `Average of avg_price` terhadap `vehicle_age_years` (difilter `<= 30` tahun agar kurva fokus ke pasar mobil bekas harian).
* **Sebaran Listing per Negara Bagian (Region Map US):** Pemetaan `state` berdasarkan `Sum of total_listings`.

> **Catatan Persistensi Docker:** Gunakan `docker compose stop` / `start` agar container hanya dihentikan sementara dan dashboard tetap tersimpan. Hindari `docker compose down -v` karena menghapus volume database. Untuk keamanan permanen saat container di-recreate, pastikan service `metabase` di `docker-compose.yml` menggunakan `volumes: - ./metabase-data:/metabase-data`.

---

## Raw Archive (MinIO)
Setiap kali ingestion berjalan, salinan asli `vehicles.csv` disimpan ke MinIO dengan struktur partisi:
```text
raw-archive/craigslist_vehicles/ingestion_date=YYYY-MM-DD/batch_id=<batch_id>/vehicles.csv
```
Lengkap dengan metadata `sha256` dan verifikasi ukuran object (`stat_object`) sebelum folder sementara lokal dibersihkan otomatis.