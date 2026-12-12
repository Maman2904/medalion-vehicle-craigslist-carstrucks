# Data Contract: Silver Layer (`silver.vehicles_clean`)

## 1. Metadata Kontrak
* **Contract Version:** `1.0.0`
* **Layer:** Silver (Cleaned, Standardized & Conformed Layer)
* **Database:** `medallion_vehicles`
* **Source Table:** `bronze.craigslist_vehicles`
* **Target Table:** `silver.vehicles_clean`
* **Primary Key:** `id` (`BIGINT`)
* **Refresh Mode:** Incremental Upsert (`MERGE` / `ON CONFLICT (id) DO UPDATE`)

---

## 2. Tujuan & Prinsip Lapisan Silver
1. **Entity Uniqueness (Deduplication):** Setiap `id` iklan hanya muncul satu kali. Jika terdapat duplikat di Bronze, diambil versi terbaru berdasarkan urutan `updated_date DESC NULLS LAST, posting_date DESC NULLS LAST, ingested_at DESC`.
2. **Strict Data Typing & Standardization:** Mengonversi tipe data ke format tegas (`BIGINT`, `NUMERIC`, `SMALLINT`, `BOOLEAN`, `TIMESTAMPTZ`) dan menormalisasi kategori teks (`lowercase`, `trim`, serta nilai default `'unknown'` untuk kategori yang kosong).
3. **Hard Reject vs. Soft Quality Flagging:**
   * **Hard Reject (Tidak masuk ke Silver):** Baris dengan `id` tidak valid/`NULL`, `url` kosong, atau `posting_date` gagal diparsing.
   * **Soft Flagging (Tetap masuk ke Silver dengan penanda):** Nilai outlier/anomali seperti `price <= 0`, `year` di luar rentang wajar, atau format `vin` tidak standar tetap disimpan dan dicatat dalam kolom `is_valid_*` serta array `dq_flags`.

---

## 3. Spesifikasi Skema, Tipe Data, & Aturan Transformasi

### A. Identitas, Waktu, & Informasi Listing
| Kolom | Tipe Data | Nullable | Aturan Transformasi & Validasi |
| :--- | :--- | :--- | :--- |
| `id` | `BIGINT` | **No** (PK) | Cast dari angka bulat valid; **Hard Reject** jika `NULL` atau non-numerik |
| `url` | `TEXT` | **No** | `TRIM(url)`; **Hard Reject** jika kosong |
| `posting_date` | `TIMESTAMPTZ` | **No** | Parse ISO-8601 ke `TIMESTAMPTZ`; **Hard Reject** jika gagal parse |
| `updated_date` | `TIMESTAMPTZ` | Yes | Parse ISO-8601 ke `TIMESTAMPTZ`; `NULL` jika kosong/tidak valid |
| `seller_type` | `TEXT` | **No** | `LOWER(TRIM)` -> domain: `['dealer', 'owner', 'unknown']` |
| `title` | `TEXT` | Yes | `NULLIF(TRIM(title), '')` |
| `description` | `TEXT` | Yes | `NULLIF(TRIM(description), '')` |

### B. Spesifikasi & Harga Kendaraan
| Kolom | Tipe Data | Nullable | Aturan Transformasi & Validasi |
| :--- | :--- | :--- | :--- |
| `price` | `NUMERIC(12,2)` | Yes | Cast numerik; Soft Check: `price > 0 AND price <= 500000` (`is_valid_price`) |
| `year` | `SMALLINT` | Yes | Cast integer; Soft Check: `year BETWEEN 1900 AND 2027` (`is_valid_year`) |
| `manufacturer` | `TEXT` | **No** | `COALESCE(NULLIF(LOWER(TRIM(manufacturer)), ''), 'unknown')` |
| `model` | `TEXT` | **No** | `COALESCE(NULLIF(LOWER(TRIM(model)), ''), 'unknown')` |
| `condition` | `TEXT` | **No** | Domain: `['new', 'like new', 'excellent', 'good', 'fair', 'salvage', 'unknown']` |
| `cylinders` | `TEXT` | **No** | `COALESCE(NULLIF(LOWER(TRIM(cylinders)), ''), 'unknown')` |
| `cylinder_count` | `SMALLINT` | Yes | Ekstrak angka dari `cylinders` (misal `'6 cylinders'` -> `6`), selain itu `NULL` |
| `fuel` | `TEXT` | **No** | Domain: `['gas', 'diesel', 'hybrid', 'electric', 'other', 'unknown']` |
| `odometer` | `BIGINT` | Yes | Cast angka bulat; Soft Check: `odometer >= 0 AND odometer <= 1000000` (`is_valid_odometer`) |
| `title_status` | `TEXT` | **No** | Domain: `['clean', 'rebuilt', 'salvage', 'missing', 'parts only', 'unknown']` |
| `transmission` | `TEXT` | **No** | Domain: `['automatic', 'manual', 'other', 'unknown']` |
| `vin` | `TEXT` | Yes | `UPPER(TRIM(vin))`; Soft Check: panjang `17` & tanpa huruf `I, O, Q` (`is_valid_vin`) |
| `drive` | `TEXT` | **No** | Domain: `['fwd', 'rwd', '4wd', 'awd', 'unknown']` |
| `type` | `TEXT` | **No** | `COALESCE(NULLIF(LOWER(TRIM(type)), ''), 'unknown')` |
| `paint_color` | `TEXT` | **No** | `LOWER(TRIM)` (normalisasi `'gray'` -> `'grey'`), default `'unknown'` |

### C. Lokasi & Wilayah
| Kolom | Tipe Data | Nullable | Aturan Transformasi & Validasi |
| :--- | :--- | :--- | :--- |
| `region` | `TEXT` | **No** | `COALESCE(NULLIF(LOWER(TRIM(region)), ''), 'unknown')` |
| `region_url` | `TEXT` | Yes | `NULLIF(TRIM(region_url), '')` |
| `state` | `TEXT` | **No** | `COALESCE(NULLIF(UPPER(TRIM(state)), ''), 'UNKNOWN')` |
| `lat` | `NUMERIC(9,6)` | Yes | Cast numerik jika `BETWEEN -90 AND 90`, selain itu `NULL` |
| `long` | `NUMERIC(9,6)` | Yes | Cast numerik jika `BETWEEN -180 AND 180`, selain itu `NULL` |
| `address_street` | `TEXT` | Yes | `NULLIF(TRIM(address_street), '')` |
| `address_city` | `TEXT` | Yes | `NULLIF(LOWER(TRIM(address_city)), '')` |
| `address_state` | `TEXT` | Yes | `NULLIF(UPPER(TRIM(address_state)), '')` |
| `address_postal_code` | `TEXT` | Yes | Hapus akhiran `.0` (contoh `'94088.0'` -> `'94088'`), pertahankan 5 digit valid |
| `address_country` | `TEXT` | Yes | `NULLIF(UPPER(TRIM(address_country)), '')` |

### D. Media, Flag, & Kualitas Data
| Kolom | Tipe Data | Nullable | Aturan Transformasi & Validasi |
| :--- | :--- | :--- | :--- |
| `image_url` | `TEXT` | Yes | `NULLIF(TRIM(image_url), '')` |
| `image_count` | `INTEGER` | **No** | Cast integer `>= 0`, default `0` |
| `delivery_available` | `BOOLEAN` | **No** | `'1'`/`'true'` -> `TRUE`, selain itu `FALSE` |
| `odometer_broken` | `BOOLEAN` | **No** | `'1'`/`'true'` -> `TRUE`, selain itu `FALSE` |
| `odometer_rolled_over` | `BOOLEAN` | **No** | `'1'`/`'true'` -> `TRUE`, selain itu `FALSE` |
| `monthly_payment` | `NUMERIC(12,2)` | Yes | Cast numerik `>= 0`, selain itu `NULL` |
| `other_attributes` | `TEXT` | Yes | `NULLIF(LOWER(TRIM(other_attributes)), '')` |
| `is_valid_price` | `BOOLEAN` | **No** | `TRUE` jika `price IS NOT NULL AND price > 0 AND price <= 500000` |
| `is_valid_year` | `BOOLEAN` | **No** | `TRUE` jika `year BETWEEN 1900 AND 2027` |
| `is_valid_odometer` | `BOOLEAN` | **No** | `TRUE` jika `odometer IS NOT NULL AND odometer >= 0 AND odometer <= 1000000` |
| `is_valid_vin` | `BOOLEAN` | **No** | `TRUE` jika `vin ~ '^[A-HJ-NPR-Z0-9]{17}$'` |
| `dq_flags` | `TEXT[]` | **No** | Array berisi kode peringatan (contoh: `['INVALID_PRICE', 'INVALID_VIN']`) |
| `bronze_batch_id` | `TEXT` | **No** | Referensi `batch_id` dari catatan Bronze sumber |
| `silver_processed_at` | `TIMESTAMPTZ` | **No** | Timestamp pemrosesan di Silver (`DEFAULT NOW()`) |

---

## 4. SLA & Ambang Batas Kualitas (Silver)
* **Uniqueness:** `0` duplikat pada kolom `id`.
* **Completeness Primary Key:** `0` baris dengan `id IS NULL` atau `posting_date IS NULL`.
* **Domain Compliance:** `100%` nilai pada kolom `seller_type`, `condition`, `fuel`, `title_status`, `transmission`, dan `drive` harus masuk dalam daftar `allowed_values`.