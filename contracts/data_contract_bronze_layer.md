# Data Contract: Bronze Layer (`bronze.craigslist_vehicles`)

## 1. Metadata Kontrak
* **Contract Version:** `1.0.0`
* **Layer:** Bronze (Raw Ingestion Layer)
* **Database:** `medallion_vehicles`
* **Schema & Table:** `bronze.craigslist_vehicles`
* **Source System:** Kaggle Dataset (`austinreese/craigslist-carstrucks-data` / `vehicles.csv`)
* **Owner:** Data Engineering Team
* **Ingestion Mode:** Append-only (Batch per chunk dari CSV)

---

## 2. Tujuan & Prinsip Lapisan Bronze
1. **Immutability & Raw Fidelity:** Menyimpan data persis seperti sumber aslinya dalam tipe `TEXT` agar tidak terjadi kegagalan *loading* akibat format kotor, karakter khusus, atau nilai outlier.
2. **Auditability & Lineage:** Setiap baris wajib memiliki informasi asal berkas (`source_file`), identitas batch (`batch_id`), dan waktu ingest (`ingested_at`).
3. **Zero Business Transformation:** Tidak dilakukan pembersihan nilai bisnis, penghapusan duplikat, maupun filter outlier pada lapisan ini.

---

## 3. Spesifikasi Skema & Kolom

### A. Kolom Sumber (Raw Payload)
Seluruh kolom di bawah bertipe `TEXT` dan bersifat *nullable* (`NULL` diperbolehkan apa adanya dari sumber):

| Kolom | Tipe Data | Nullable | Keterangan Sumber |
| :--- | :--- | :--- | :--- |
| `id` | `TEXT` | Yes | ID iklan Craigslist mentah |
| `url` | `TEXT` | Yes | URL halaman iklan |
| `region` | `TEXT` | Yes | Nama wilayah Craigslist |
| `region_url` | `TEXT` | Yes | URL subdomain wilayah |
| `price` | `TEXT` | Yes | Harga jual mentah (USD) |
| `year` | `TEXT` | Yes | Tahun kendaraan mentah |
| `manufacturer` | `TEXT` | Yes | Merek/pabrikan kendaraan |
| `model` | `TEXT` | Yes | Model/varian kendaraan |
| `condition` | `TEXT` | Yes | Kondisi kendaraan |
| `cylinders` | `TEXT` | Yes | Jumlah silinder mesin |
| `fuel` | `TEXT` | Yes | Jenis bahan bakar |
| `odometer` | `TEXT` | Yes | Jarak tempuh mentah (mil) |
| `title_status` | `TEXT` | Yes | Status dokumen kepemilikan |
| `transmission` | `TEXT` | Yes | Jenis transmisi |
| `vin` | `TEXT` | Yes | *Vehicle Identification Number* |
| `drive` | `TEXT` | Yes | Sistem penggerak roda |
| `size` | `TEXT` | Yes | Ukuran bodi kendaraan |
| `type` | `TEXT` | Yes | Tipe bodi kendaraan |
| `paint_color` | `TEXT` | Yes | Warna cat eksterior |
| `image_url` | `TEXT` | Yes | URL gambar utama |
| `description` | `TEXT` | Yes | Teks deskripsi lengkap iklan |
| `county` | `TEXT` | Yes | Nama *county* |
| `state` | `TEXT` | Yes | Kode negara bagian iklan |
| `lat` | `TEXT` | Yes | Garis lintang (*latitude*) |
| `long` | `TEXT` | Yes | Garis bujur (*longitude*) |
| `posting_date` | `TEXT` | Yes | Waktu posting mentah (ISO-8601 string) |
| `seller_type` | `TEXT` | Yes | Jenis penjual (`dealer` / `owner`) |
| `title` | `TEXT` | Yes | Judul iklan |
| `updated_date` | `TEXT` | Yes | Waktu pembaruan iklan mentah |
| `address_street` | `TEXT` | Yes | Alamat jalan |
| `address_city` | `TEXT` | Yes | Kota alamat |
| `address_state` | `TEXT` | Yes | Negara bagian alamat |
| `address_postal_code` | `TEXT` | Yes | Kode pos mentah |
| `address_country` | `TEXT` | Yes | Kode negara alamat |
| `image_count` | `TEXT` | Yes | Jumlah foto pada iklan |
| `image_urls` | `TEXT` | Yes | Daftar URL seluruh foto |
| `delivery_available` | `TEXT` | Yes | Flag pengiriman (`0`/`1`) |
| `odometer_broken` | `TEXT` | Yes | Flag odometer rusak (`0`/`1`) |
| `odometer_rolled_over` | `TEXT` | Yes | Flag odometer berputar ulang (`0`/`1`) |
| `monthly_payment` | `TEXT` | Yes | Estimasi cicilan bulanan |
| `other_attributes` | `TEXT` | Yes | Catatan atribut tambahan |

### B. Kolom Metadata Ingest (Wajib)
| Kolom | Tipe Data | Nullable | Aturan |
| :--- | :--- | :--- | :--- |
| `batch_id` | `TEXT` | **No** | Format `batch_YYYYMMDD_HHMMSS_cXXXX` |
| `source_file` | `TEXT` | **No** | Nama file sumber (contoh: `vehicles.csv`) |
| `ingested_at` | `TIMESTAMPTZ` | **No** | Timestamp UTC saat batch dijalankan (`DEFAULT NOW()`) |

---

## 4. Aturan Kualitas Data & SLA (Bronze)
* **Completeness Check:** Total baris yang masuk per `run_id` di `bronze.craigslist_vehicles` harus sama dengan total baris pada file CSV sumber.
* **Metadata Integrity:** `batch_id`, `source_file`, dan `ingested_at` dilarang `NULL`.
* **Schema Drift Handling:** Jika file CSV memiliki kolom tambahan di luar daftar kontrak, kolom tersebut diabaikan saat ingest ke tabel utama (atau dicatat di log); jika ada kolom yang hilang pada sumber, diisi `NULL`.