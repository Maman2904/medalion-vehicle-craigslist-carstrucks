# Data Contract: Pipeline Analitik Pasar Mobil Bekas (`medallion_vehicles`)

Dokumen ini mendefinisikan **kontrak data (Data Contract)** resmi untuk pipeline ETL **Medallion Architecture (Bronze → Silver → Gold)** pada dataset **Craigslist Cars+Trucks**, mencakup sumber data, skema tabel, aturan transformasi, ambang batas kualitas data (SLA/DQC), serta antarmuka konsumsi untuk tim BI/Analytics.

---

## 1. Informasi Umum & Kepemilikan

| Atribut | Nilai |
| :--- | :--- |
| **Contract ID** | `dc-craigslist-medallion-v2` |
| **Versi** | `2.0.0` |
| **Owner / Maintainer** | Data Engineering Team |
| **Sumber Data** | Kaggle REST API (`austinreese/craigslist-carstrucks-data`) |
| **Format Sumber** | CSV (`vehicles.csv`) |
| **Storage Warehouse** | PostgreSQL (`medallion_vehicles`) |
| **Raw Archive** | MinIO (`raw-archive/craigslist_vehicles/...`) |
| **Orkestrasi** | Apache Airflow 2.8.1 (`craigslist_medallion_pipeline`) |
| **Timezone Standar** | `Asia/Jakarta` (WIB) |
| **Konsumen Utama** | Metabase BI Dashboard (`Analitik Pasar Mobil Bekas`) |

---

## 2. Arsitektur Aliran & SLA

```text
Kaggle API -> Bronze (Full Refresh atomik) + MinIO Archive (SHA-256)
           -> Silver (Cleansing, Regex Parsing, Quality Flags)
           -> Gold   (Star Schema: Valid & Non-Duplicate VIN)
           -> DQC    (Fail-fast Validation)
           -> Views  (Dashboard Data Marts)
```

* **Frekuensi Update:** Sesuai jadwal Airflow DAG (`craigslist_medallion_pipeline`) atau eksekusi manual.
* **Freshness SLA:** Data di layer Gold dan Data Mart views diperbarui secara atomik segera setelah task `build_gold` dan `quality_check` berstatus `SUCCESS`.
* **Idempotensi:** Setiap layer dirancang untuk mendukung *full refresh* atomik sehingga aman dijalankan ulang (*retry/backfill*) tanpa menghasilkan duplikasi data.

---

## 3. Raw Archive Contract (MinIO)

* **Bucket:** `raw-archive`
* **Struktur Path:**
  ```text
  raw-archive/craigslist_vehicles/ingestion_date=YYYY-MM-DD/batch_id=<batch_id>/vehicles.csv
  ```
* **Jaminan Integritas:**
  * Setiap objek wajib memiliki metadata checksum **`sha256`**.
  * Ukuran objek di MinIO wajib diverifikasi dengan `stat_object` sebelum file sementara lokal dihapus.

---

## 4. Kontrak Skema per Layer

### 4.1 Bronze Layer (`bronze.craigslist_vehicles`)
Menyimpan data mentah hasil streaming dari `vehicles.csv` dengan perubahan minimal (seluruh kolom sumber dipertahankan dalam tipe teks untuk mencegah kegagalan parsing di tahap ingest).

* **Aturan Ingest:** Chunking 25.000 baris, `COPY FROM STDIN`, staging table → full refresh atomik.
* **Kolom Metadata Tambahan:** `batch_id`, `ingested_at` (timezone `Asia/Jakarta`).

---

### 4.2 Silver Layer (`silver.vehicles_clean`)
Data hasil pembersihan, standarisasi tipe data, validasi koordinat, serta penandaan (*flagging*) kualitas data.

#### Aturan Hard-Reject (Baris Dibuang)
Baris **wajib dibuang** dari Silver jika memenuhi salah satu kondisi:
1. `id` kosong (`NULL`/blank) atau bukan angka valid.
2. `url` kosong (`NULL`/blank).
3. `posting_date` kosong atau tidak sesuai format tanggal valid.

#### Aturan Safe Parsing & Validasi
* Parsing numerik (`price`, `year`, `odometer`, `lat`, `long`) dan tanggal menggunakan validasi **regex** agar satu baris rusak tidak menggagalkan keseluruhan transaksi.
* `latitude` valid berada pada rentang $[-90, 90]$.
* `longitude` valid berada pada rentang $[-180, 180]$.

#### Soft Quality Flags (Kolom Boolean)
| Kolom Flag | Aturan Logika (`TRUE` jika) |
| :--- | :--- |
| `is_valid_price` | $\text{price} > 0 \text{ dan } \text{price} < 1.000.000$ |
| `is_valid_year` | $1886 \le \text{year} \le (\text{tahun saat ini} + 1)$ |
| `is_valid_odometer` | $\text{odometer} \ge 0 \text{ dan } \text{odometer} < 1.000.000$ |
| `is_duplicate_vin` | `FALSE` hanya untuk listing terbaru per `vin`; `TRUE` untuk baris duplikat lebih lama |

---

### 4.3 Gold Layer (Star Schema — `gold.*`)

#### Filter Masuk ke Gold Layer
Hanya baris dari `silver.vehicles_clean` yang memenuhi **seluruh** kriteria berikut yang boleh masuk ke `gold.fact_listing`:
```sql
WHERE is_valid_price = TRUE
  AND is_valid_year = TRUE
  AND is_valid_odometer = TRUE
  AND is_duplicate_vin = FALSE
```

#### A. Tabel `gold.dim_vehicle`
| Kolom | Tipe Data | Constraint | Deskripsi |
| :--- | :--- | :--- | :--- |
| `vehicle_key` | `BIGSERIAL` | `PRIMARY KEY` | Surrogate key kendaraan |
| `manufacturer` | `TEXT` | Nullable | Merek kendaraan (mis. `ford`, `toyota`) |
| `model` | `TEXT` | Nullable | Model kendaraan |
| `model_year` | `INT` | `NOT NULL` | Tahun produksi kendaraan |
| `condition` | `TEXT` | Nullable | Kondisi kendaraan |
| `cylinders` | `TEXT` | Nullable | Jumlah silinder mesin |
| `fuel` | `TEXT` | Nullable | Jenis bahan bakar |
| `transmission` | `TEXT` | Nullable | Tipe transmisi |
| `drive` | `TEXT` | Nullable | Sistem penggerak (`4wd`, `fwd`, `rwd`) |
| `size` | `TEXT` | Nullable | Ukuran kendaraan |
| `vehicle_type` | `TEXT` | Nullable | Tipe bodi (sedan, SUV, truck, dll.) |
| `paint_color` | `TEXT` | Nullable | Warna cat |
| `title_status` | `TEXT` | Nullable | Status dokumen/title |

* **Unique Constraint (`uq_dim_vehicle`):** Kombinasi seluruh atribut kendaraan (`manufacturer` s.d. `title_status`).

#### B. Tabel `gold.dim_location`
| Kolom | Tipe Data | Constraint | Deskripsi |
| :--- | :--- | :--- | :--- |
| `location_key` | `BIGSERIAL` | `PRIMARY KEY` | Surrogate key lokasi |
| `state` | `TEXT` | Nullable | Kode negara bagian US (2 huruf) |
| `region` | `TEXT` | Nullable | Nama region Craigslist |
| `region_url` | `TEXT` | Nullable | URL region |
| `latitude` | `DOUBLE PRECISION` | Nullable | Lintang geografis |
| `longitude` | `DOUBLE PRECISION` | Nullable | Bujur geografis |

* **Unique Constraint (`uq_dim_location`):** `(state, region, latitude, longitude)`.

#### C. Tabel `gold.dim_date`
| Kolom | Tipe Data | Constraint | Deskripsi |
| :--- | :--- | :--- | :--- |
| `date_key` | `INT` | `PRIMARY KEY` | Format `YYYYMMDD` |
| `full_date` | `DATE` | `NOT NULL, UNIQUE` | Tanggal penuh posting |
| `posting_year` | `INT` | `NOT NULL` | Tahun posting |
| `posting_month` | `INT` | `NOT NULL` | Bulan posting ($1\text{--}12$) |
| `posting_day` | `INT` | `NOT NULL` | Tanggal hari ($1\text{--}31$) |
| `year_month` | `TEXT` | `NOT NULL` | Format `YYYY-MM` |
| `day_of_week` | `INT` | `NOT NULL` | Indeks hari dalam minggu |
| `is_weekend` | `BOOLEAN` | `NOT NULL` | Penanda akhir pekan |

#### D. Tabel `gold.fact_listing`
| Kolom | Tipe Data | Constraint | Deskripsi |
| :--- | :--- | :--- | :--- |
| `listing_id` | `BIGINT` | `PRIMARY KEY` | ID unik asli dari Craigslist |
| `vehicle_key` | `BIGINT` | `NOT NULL, FK -> dim_vehicle` | Relasi ke dimensi kendaraan |
| `location_key` | `BIGINT` | `NOT NULL, FK -> dim_location` | Relasi ke dimensi lokasi |
| `date_key` | `INT` | `NOT NULL, FK -> dim_date` | Relasi ke dimensi tanggal |
| `vin` | `TEXT` | Nullable | Vehicle Identification Number |
| `url` | `TEXT` | Nullable | Tautan asli iklan |
| `price` | `NUMERIC(12,2)` | `NOT NULL, CHECK (price > 0)` | Harga jual kendaraan (USD) |
| `odometer` | `DOUBLE PRECISION` | `NOT NULL, CHECK (odometer >= 0)` | Jarak tempuh kendaraan |
| `vehicle_age_years` | `INT` | Nullable | Umur kendaraan saat iklan diposting |
| `posting_date` | `TIMESTAMPTZ` | Nullable | Waktu posting iklan |
| `created_at` | `TIMESTAMPTZ` | `DEFAULT NOW()` | Waktu record dimasukkan ke Gold |

---

## 5. Kontrak Data Mart Views (Konsumsi BI / Metabase)

Semua Data Mart berbentuk **`VIEW`** di schema `gold`:

| View Name | Granularitas / Fungsi | Konsumsi Dashboard Metabase |
| :--- | :--- | :--- |
| `gold.mart_executive_kpi` | Agregat tunggal (global) | 4 KPI Scorecards (Total Listing Valid, Overall Avg Price, Overall Median Price, Total Manufacturers) |
| `gold.mart_price_trend` | Per `year_month`, `manufacturer`, `condition` | Line Chart Tren Harga Bulanan (`Average of avg_price`) |
| `gold.mart_depreciation` | Per `vehicle_age_years`, `manufacturer`, `condition` | Line Chart Kurva Depresiasi Harga (difilter $\le 30$ tahun di dashboard) |
| `gold.mart_popular_by_region` | Per `state`, `region`, `manufacturer` | Row Chart Top 10 Merek Terpopuler & Region Map US |

---

## 6. Data Quality Checks (Fail-Fast Gate)

Pipeline **wajib gagal (fail-fast)** pada task `quality_check.py` jika salah satu pemeriksaan di bawah tidak terpenuhi:

1. **Non-Empty Check:** `COUNT(*) > 0` untuk `gold.fact_listing`, `gold.dim_vehicle`, `gold.dim_location`, dan `gold.dim_date`.
2. **Null Key & Metric Check:** Tidak ada nilai `NULL` pada `vehicle_key`, `location_key`, `date_key`, `price`, dan `model_year`.
3. **Domain Check:** Tidak ada baris dengan `price <= 0` atau `odometer < 0` di `gold.fact_listing`.
4. **Uniqueness Check:** Tidak ada duplikat `listing_id` di `gold.fact_listing`.

---

## 7. Kebijakan Perubahan Skema (Evolution Policy)

* **Breaking Change** (menghapus kolom, mengganti nama kolom, mengubah tipe data di schema `gold`): wajib menaikkan versi kontrak (`MAJOR`), memperbarui `sql_v2/05_create_gold.sql` dan `sql_v2/06_create_data_marts.sql`, serta menginformasikan ke pemilik dashboard Metabase.
* **Non-Breaking Change** (menambah kolom nullable atau index baru): cukup menaikkan versi `MINOR` dan memperbarui dokumen ini.