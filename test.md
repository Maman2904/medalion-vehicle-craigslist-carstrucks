# Panduan Uji Coba & Menjalankan Pipeline Medallion Vehicles (End-to-End)

Dokumen ini berisi langkah lengkap untuk menyiapkan, menguji per komponen (script Python & SQL), hingga menjalankan orkestrasi penuh di Apache Airflow beserta penyimpanan arsip MinIO dan PostgreSQL.

---

## Ringkasan Akses Service

| Service                 | URL / Host                               | Port                            | Kredensial / Catatan                                         |
| :---------------------- | :--------------------------------------- | :------------------------------ | :----------------------------------------------------------- |
| **Airflow UI**          | `http://localhost:8080`                  | `8080`                          | User: `airflow` / Pass: `airflow`                            |
| **MinIO Console**       | `http://localhost:9001`                  | `9001`                          | User: `minioadmin` / Pass: `minioadmin`                      |
| **MinIO S3 API**        | `localhost` (host) / `minio` (Docker)    | `9000`                          | Bucket default: `raw-archive`                                |
| **PostgreSQL**          | `localhost` (host) / `postgres` (Docker) | `5433` (host) / `5432` (Docker) | User: `airflow` / Pass: `airflow` / DB: `medallion_vehicles` |
| **Jupyter Notebook**    | `http://localhost:8888`                  | `8888`                          | Token: `admin`                                               |
| **Flower** _(opsional)_ | `http://localhost:5555`                  | `5555`                          | Jalankan dengan `--profile flower`                           |

---

## Tahap 1: Cek `.env` & Jalankan Semua Container Docker

1. Pastikan file `.env` di root project sudah berisi kredensial Kaggle Anda:

   ```env
   KAGGLE_USERNAME=username_kaggle_anda
   KAGGLE_KEY=api_key_kaggle_anda
   ```

   Dan konfigurasi penting berikut sudah aktif di `.env`:
   - `AIRFLOW_UID=50000`
   - `_PIP_ADDITIONAL_REQUIREMENTS=kagglehub pandas minio`
   - `PGHOST=localhost`, `PGPORT=5433`, `PGDATABASE=medallion_vehicles`, `PGUSER=airflow`, `PGPASSWORD=airflow`
   - `USE_MINIO=true`, `MINIO_ENDPOINT=localhost:9000`, `MINIO_ACCESS_KEY=minioadmin`, `MINIO_SECRET_KEY=minioadmin`, `MINIO_BUCKET=raw-archive`

2. Jalankan service Docker (jika ingin reset bersih dari awal, gunakan `docker compose down -v` terlebih dahulu; jika database sudah dibuat dan ingin dipertahankan, cukup `docker compose up -d`):

   **Jika mulai dari nol / reset bersih:**

   ```powershell
   docker compose down -v
   docker compose up airflow-init
   docker compose up -d
   ```

   **Jika hanya menyalakan / update container tanpa menghapus volume:**

   ```powershell
   docker compose up -d
   ```

3. Cek status container sampai semua `running` / `healthy`:
   ```powershell
   docker compose ps
   ```
   > **Catatan:** Pada start pertama kali setelah menambah `_PIP_ADDITIONAL_REQUIREMENTS`, service Airflow membutuhkan ±1–2 menit untuk menginstall `kagglehub`, `pandas`, dan `minio`.

---

## Tahap 2: Buat Database & Tabel Awal di PostgreSQL

Jika database `medallion_vehicles` dan schema Medallion belum dibuat, jalankan perintah berikut:

```powershell
docker compose exec postgres psql -U airflow -c "CREATE DATABASE medallion_vehicles;"
Get-Content -Raw sql/01_create_schemas.sql | docker compose exec -T postgres psql -U airflow -d medallion_vehicles
Get-Content -Raw sql/02_create_bronze.sql | docker compose exec -T postgres psql -U airflow -d medallion_vehicles
Get-Content -Raw sql/03_create_silver.sql | docker compose exec -T postgres psql -U airflow -d medallion_vehicles
Get-Content -Raw sql/05_create_gold.sql | docker compose exec -T postgres psql -U airflow -d medallion_vehicles
```

Verifikasi tabel sudah terbentuk:

```powershell
docker compose exec postgres psql -U airflow -d medallion_vehicles -c "\dn"
docker compose exec postgres psql -U airflow -d medallion_vehicles -c "\dt bronze.*; \dt silver.*; \dt gold.*;"
```

> **Akses lewat GUI (DBeaver / pgAdmin / dll.):** gunakan Host `127.0.0.1`, Port `5433`, Database `medallion_vehicles`, Username `airflow`, Password `airflow`.

---

## Tahap 3: Test Pipeline Secara Manual per Script (PowerShell)

Langkah ini opsional namun sangat disarankan untuk memverifikasi setiap tahap sebelum dijalankan lewat Airflow.

### 3.1 Siapkan Virtual Environment & Muat `.env`

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Muat isi .env ke sesi PowerShell saat ini
Get-Content .env | ForEach-Object {
    if ($_ -match '^\s*([^#][^=]+)=(.*)$') {
        [Environment]::SetEnvironmentVariable($matches[1].Trim(), $matches[2].Trim(), "Process")
    }
}
```

### 3.2 Jalankan Unit & Static Tests (`pytest`)

```powershell
pytest -v tests/test_bronze.py tests/test_silver.py tests/test_gold.py
```

> **Peringatan:** Jangan set `TEST_DATABASE_URL` ke database utama `medallion_vehicles`, karena fixture integrasi di `test_silver.py` dan `test_gold.py` bersifat destruktif (`DROP SCHEMA ... CASCADE`).

### 3.3 Download Dataset dari Kaggle

```powershell
python scripts/download_dataset.py
```

Hasilnya tersimpan di `data/vehicles.csv`.

### 3.4 Validasi File CSV Sumber

```powershell
python scripts/validate_source.py --file data/vehicles.csv
```

### 3.5 Arsip Raw CSV ke MinIO

```powershell
python scripts/archive_to_minio.py --file data/vehicles.csv
```

Buka `http://localhost:9001` (login `minioadmin` / `minioadmin`) dan pastikan file `vehicles.csv` masuk ke bucket `raw-archive`.

### 3.6 Ingest Data ke Layer Bronze

```powershell
python scripts/ingest_bronze.py --file data/vehicles.csv
```

### 3.7 Transformasi Silver, Build Gold, dan Buat Mart Views

```powershell
# (Opsional) cek dry-run terlebih dahulu
python scripts/run_sql.py --files 04_transform_silver.sql 06_build_gold.sql 07_create_mart.sql --dry-run

# Eksekusi SQL transformasi
python scripts/run_sql.py --files 04_transform_silver.sql 06_build_gold.sql 07_create_mart.sql
```

### 3.8 Cek Hasil Sementara di PostgreSQL

```powershell
docker compose exec postgres psql -U airflow -d medallion_vehicles -c "SELECT (SELECT COUNT(*) FROM bronze.craigslist_vehicles) AS bronze, (SELECT COUNT(*) FROM silver.vehicles_clean) AS silver, (SELECT COUNT(*) FROM gold.fact_vehicle_listings) AS gold_fact;"
```

---

## Tahap 4: Jalankan Pipeline End-to-End di Apache Airflow

### 4.1 Buat Airflow Connection `vehicles_postgres`

Jalankan salah satu cara berikut:

- **Via CLI (langsung 1 perintah):**
  ```powershell
  docker compose exec airflow-webserver airflow connections add vehicles_postgres --conn-type postgres --conn-host postgres --conn-schema medallion_vehicles --conn-login airflow --conn-password airflow --conn-port 5432
  ```
- **Via Airflow UI (`http://localhost:8080`):** masuk ke **Admin → Connections → +**, isi:
  - **Connection Id:** `vehicles_postgres`
  - **Connection Type:** `Postgres`
  - **Host:** `postgres`
  - **Schema:** `medallion_vehicles`
  - **Login:** `airflow`
  - **Password:** `airflow`
  - **Port:** `5432`

### 4.2 Trigger DAG `medallion_vehicles_pipeline`

1. Buka `http://localhost:8080` (login: `airflow` / `airflow`).
2. Cari DAG **`medallion_vehicles_pipeline`**.
3. Nyalakan toggle di sebelah kiri nama DAG (**Unpause**).
4. Klik tombol **▶ (Trigger DAG)** di kanan.
5. Klik nama DAG dan pantau tab **Grid** atau **Graph** sampai ke-8 task selesai berwarna hijau:
   1. `download_dataset`
   2. `validate_source`
   3. `archive_raw_to_minio_optional`
   4. `ingest_bronze`
   5. `transform_silver`
   6. `build_gold`
   7. `create_or_refresh_mart_views`
   8. `check_layer_counts`

---

## Tahap 5: Verifikasi Akhir (PostgreSQL & MinIO)

1. **Cek jumlah baris tiap layer & KPI Mart di PostgreSQL:**
   ```powershell
   docker compose exec postgres psql -U airflow -d medallion_vehicles -c "SELECT (SELECT COUNT(*) FROM bronze.craigslist_vehicles) AS bronze, (SELECT COUNT(*) FROM silver.vehicles_clean) AS silver, (SELECT COUNT(*) FROM gold.fact_vehicle_listings) AS gold_fact;"
   docker compose exec postgres psql -U airflow -d medallion_vehicles -c "SELECT * FROM mart.vw_vehicle_kpi;"
   ```
2. **Cek arsip di MinIO:**
   - Buka `http://localhost:9001` → **Buckets → `raw-archive` → `craigslist_vehicles/ingestion_date=.../batch_id=.../vehicles.csv`**.
3. **Cek log validasi di Airflow UI:**
   - Buka task **`check_layer_counts` → Logs / XCom** untuk melihat ringkasan jumlah baris `bronze_rows`, `silver_rows`, dan `gold_fact_rows`.

---

## Tahap 6: (Opsional) Aktifkan Penjadwalan & Notifikasi Kegagalan

Jika run manual sudah berhasil dan ingin berjalan terjadwal otomatis:

1. Edit `.env` dan aktifkan variabel berikut sesuai kebutuhan:
   ```env
   VEHICLES_DAG_SCHEDULE=@daily
   ALERT_WEBHOOK_URL=https://hooks.slack.com/services/...
   AIRFLOW_ALERT_EMAIL=email_anda@example.com
   ```
2. Restart Airflow agar env baru terbaca:
   ```powershell
   docker compose up -d
   ```

---

## Troubleshooting Cepat

- **`role "airflow" does not exist` di GUI DB:** pastikan Port di GUI mengarah ke **`5433`** (Docker), bukan `5432` (Postgres lokal Windows).
- **`Environment variable ... belum diatur` saat menjalankan script lokal:** jalankan ulang snippet pemuat `.env` di Langkah 3.1 pada sesi PowerShell yang aktif.
- **`ModuleNotFoundError` di Airflow worker:** tunggu proses instalasi `_PIP_ADDITIONAL_REQUIREMENTS` selesai setelah `docker compose up -d`, atau cek log worker dengan `docker compose logs -f airflow-worker`.
- **Ingin menghentikan semua container:**
  ```powershell
  docker compose down
  ```
