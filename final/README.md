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

ID DAG dan nama dashboard dipertahankan untuk menelusuri bukti pengujian. Di laptop demo, jalankan Check-Final.ps1 dari folder recovery lama. Untuk instalasi baru di mesin terpisah, ikuti [SETUP.md](docs/SETUP.md). Jangan menyalin paket ini ke atas instalasi demo.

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
