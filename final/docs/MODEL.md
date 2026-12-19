# Kontrak data dan relasi

| Lapisan | Unit dan aturan | Implementasi |
|---|---|---|
| Bronze | Satu baris per record CSV per snapshot, termasuk pengulangan. Kombinasi sumber dan SHA-256 unik di manifest. UUID menghubungkan batch. | SQL 02 dan 08, scripts/snapshot_v3.py |
| Silver | Satu baris per ID numerik. URL dan tanggal posting wajib terisi. Urutan terbaru memakai posting_date, ingested_at dan source_batch_id. | SQL 03 dan 04 |
| Gold | Satu fakta per ID iklan dengan dua dimensi. Data gagal aturan tetap tersedia untuk audit. | SQL 05 dan 06 |
| Mart | 5 view inti, 3 analisis pasar dan 3 analisis VIN. View biasa membaca tabel aktif. | SQL 07 dan 09 |

```mermaid
erDiagram
 INGESTION_MANIFEST ||--|{ BRONZE : batch_id
 BRONZE ||--o| VEHICLES_CLEAN : seleksi
 VEHICLES_CLEAN ||--|| FACT_VEHICLE_LISTINGS : listing_id
 DIM_VEHICLE ||--o{ FACT_VEHICLE_LISTINGS : vehicle_key
 DIM_LOCATION ||--o{ FACT_VEHICLE_LISTINGS : location_key
```

Relasi Bronze ke Silver menunjukkan alur logis. Dimensi kendaraan mewakili kombinasi atribut, bukan identitas fisik. Bronze menyimpan file berbeda secara utuh. Silver dan Gold memakai upsert sehingga ID lama tidak otomatis hilang saat file sumber berubah. File identik tetap diunduh untuk dihitung hash-nya. Arsip MinIO berjalan setelah commit Bronze dan bisa dicoba ulang.

**Lolos validasi** berarti harga di atas 0 dan di bawah USD 1 juta, tahun model dari 1886 sampai tahun pemrosesan + 1 dan odometer dari 0 sampai kurang dari 1 juta. Satuan odometer belum dikonfirmasi. VIN dirapikan dengan trim dan huruf besar. Kolom kosong menjadi NULL. Tidak ada validasi format VIN. ID terlalu besar atau tanggal tidak dapat di-cast berpotensi menggagalkan transformasi.

**Kontrol setelah Gold** mencocokkan manifest, jumlah layer, kunci dimensi, batch dan konsistensi flag. Kegagalan menghentikan task mart. Tabel Gold yang sudah commit tetap dapat dibaca view lama. Hindari menyajikan run gagal.

**VIN** memakai posting_date terbaru, lalu ingested_at dan ID terbesar. Metode A mengambil seluruh iklan valid. B memilih terbaru sebelum validasi. C memilih terbaru setelah validasi. Ketiganya mempertahankan setiap iklan valid tanpa VIN. View mart tidak memaparkan nilai VIN mentah.
