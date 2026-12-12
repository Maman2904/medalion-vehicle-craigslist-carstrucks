# Data Contract: Gold Layer (`gold.*`)

## 1. Metadata Kontrak
* **Contract Version:** `1.0.0`
* **Layer:** Gold (Curated Dimensional Model / Star Schema)
* **Database:** `medallion_vehicles`
* **Source Table:** `silver.vehicles_clean`
* **Target Tables:**
  * `gold.dim_vehicle`
  * `gold.dim_location`
  * `gold.fact_vehicle_listings`
* **Consumer Downstream:** Data Mart (`mart.*`) & Looker Studio BI

---

## 2. Tujuan & Prinsip Lapisan Gold
1. **Dimensional Modeling (Star Schema):** Memisahkan atribut deskriptif ke tabel dimensi (`dim_vehicle`, `dim_location`) dan metrik transaksi/listing ke tabel fakta (`fact_vehicle_listings`) agar kueri analitik cepat dan konsisten.
2. **Business Readiness:** Menyediakan flag agregat `is_clean_listing` untuk memudahkan penyaringan iklan dengan harga, tahun, dan odometer yang valid saat menghitung KPI bisnis (seperti rata-rata dan median harga pasar).
3. **Referential Integrity:** Setiap baris pada `fact_vehicle_listings` harus terhubung secara valid ke kunci pengganti (*surrogate key*) pada tabel dimensi.

---

## 3. Spesifikasi Tabel Dimensi & Fakta

### A. `gold.dim_vehicle` (Dimensi Spesifikasi Kendaraan)
* **Grain:** Satu kombinasi unik spesifikasi teknis kendaraan.
* **Natural Key:** `(manufacturer, model, year, type, fuel, transmission, drive, cylinders)`

| Kolom | Tipe Data | Nullable | Keterangan & Aturan |
| :--- | :--- | :--- | :--- |
| `vehicle_sk` | `BIGSERIAL` | **No** (PK) | *Surrogate key* auto-increment |
| `manufacturer` | `TEXT` | **No** | Pabrikan kendaraan (default `'unknown'`) |
| `model` | `TEXT` | **No** | Model kendaraan (default `'unknown'`) |
| `year` | `SMALLINT` | Yes | Tahun model kendaraan |
| `type` | `TEXT` | **No** | Tipe bodi (default `'unknown'`) |
| `fuel` | `TEXT` | **No** | Jenis bahan bakar (default `'unknown'`) |
| `transmission` | `TEXT` | **No** | Jenis transmisi (default `'unknown'`) |
| `drive` | `TEXT` | **No** | Sistem penggerak roda (default `'unknown'`) |
| `cylinders` | `TEXT` | **No** | Label jumlah silinder (default `'unknown'`) |
| `cylinder_count` | `SMALLINT` | Yes | Nilai numerik jumlah silinder |

### B. `gold.dim_location` (Dimensi Geografis & Wilayah)
* **Grain:** Satu kombinasi unik wilayah Craigslist dan alamat kota/kode pos.
* **Natural Key:** `(region, state, address_city, address_state, address_postal_code, address_country)`

| Kolom | Tipe Data | Nullable | Keterangan & Aturan |
| :--- | :--- | :--- | :--- |
| `location_sk` | `BIGSERIAL` | **No** (PK) | *Surrogate key* auto-increment |
| `region` | `TEXT` | **No** | Wilayah listing Craigslist |
| `state` | `TEXT` | **No** | Kode negara bagian listing (2 huruf) |
| `address_city` | `TEXT` | **No** | Kota alamat (default `'unknown'`) |
| `address_state` | `TEXT` | **No** | Negara bagian alamat (default `'unknown'`) |
| `address_postal_code` | `TEXT` | Yes | Kode pos 5 digit (`NULL` jika tidak tersedia) |
| `address_country` | `TEXT` | **No** | Kode negara (default `'unknown'`) |

### C. `gold.fact_vehicle_listings` (Tabel Fakta Listing Kendaraan)
* **Grain:** Satu iklan kendaraan unik (`listing_id` = `silver.vehicles_clean.id`).

| Kolom | Tipe Data | Nullable | Keterangan & Aturan Bisnis |
| :--- | :--- | :--- | :--- |
| `listing_id` | `BIGINT` | **No** (PK) | Dipetakan langsung dari `silver.vehicles_clean.id` |
| `vehicle_sk` | `BIGINT` | **No** (FK) | Referensi ke `gold.dim_vehicle(vehicle_sk)` |
| `location_sk` | `BIGINT` | **No** (FK) | Referensi ke `gold.dim_location(location_sk)` |
| `posting_date` | `TIMESTAMPTZ` | **No** | Timestamp lengkap iklan diposting |
| `posting_day` | `DATE` | **No** | Tanggal posting (`DATE(posting_date AT TIME ZONE 'UTC')`) untuk agregasi harian |
| `seller_type` | `TEXT` | **No** | Jenis penjual (`dealer`, `owner`, `unknown`) |
| `condition` | `TEXT` | **No** | Kondisi kendaraan |
| `title_status` | `TEXT` | **No** | Status dokumen kendaraan |
| `paint_color` | `TEXT` | **No** | Warna cat kendaraan |
| `price` | `NUMERIC(12,2)` | Yes | Harga penawaran kendaraan (USD) |
| `odometer` | `BIGINT` | Yes | Jarak tempuh kendaraan (mil) |
| `image_count` | `INTEGER` | **No** | Jumlah foto pada iklan (`>= 0`) |
| `delivery_available` | `BOOLEAN` | **No** | Status ketersediaan pengiriman |
| `odometer_broken` | `BOOLEAN` | **No** | Status kerusakan odometer |
| `odometer_rolled_over` | `BOOLEAN` | **No** | Status odometer berputar ulang |
| `is_clean_listing` | `BOOLEAN` | **No** | `TRUE` jika `is_valid_price AND is_valid_year AND is_valid_odometer` bernilai `TRUE` |
| `gold_updated_at` | `TIMESTAMPTZ` | **No** | Waktu pembaruan terakhir baris fakta |

---

## 4. Definisi Metrik Bisnis & SLA (Gold)
1. **Metric Definitions:**
   * **Total Listings:** `COUNT(listing_id)`
   * **Clean Listings:** `COUNT(listing_id) FILTER (WHERE is_clean_listing = TRUE)`
   * **Average Clean Price:** `AVG(price) FILTER (WHERE is_clean_listing = TRUE AND price > 0)`
   * **Median Clean Price:** `PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY price) FILTER (WHERE is_clean_listing = TRUE AND price > 0)`
   * **Average Clean Odometer:** `AVG(odometer) FILTER (WHERE is_clean_listing = TRUE AND odometer >= 0)`
2. **Quality & Integrity Rules:**
   * **Zero Orphan Facts:** `0` baris di `gold.fact_vehicle_listings` yang memiliki `vehicle_sk IS NULL` atau `location_sk IS NULL`.
   * **Row Parity:** Jumlah baris di `gold.fact_vehicle_listings` harus sama persis dengan jumlah baris di `silver.vehicles_clean`.