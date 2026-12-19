# Bukti pengujian · 19 Desember 2026

Sumber [ekstrak log](../evidence/runs.json), [hasil gudang data](../evidence/warehouse.txt) dan [rekonsiliasi VIN](../evidence/vin.txt). Waktu UTC di bawah mengacu pada ID run.

| Run | Hasil task | Insert Bronze | Reuse |
|---|---|---:|---|
| 06.38 | Scheduler mendeteksi zombie job. Tidak ada bukti run lengkap. | — | — |
| 06.51 | 5 sukses setelah retry koneksi TLS Kaggle | 295.451 | Tidak |
| 07.25 | 5 sukses | 0 | Ya |

Kedua run lengkap memakai SHA-256 dan batch yang sama. Bronze, Silver dan fakta Gold masing-masing 295.451 baris. Keempat indikator kesalahan bernilai nol. Jangan menyimpulkan peningkatan kecepatan dari dua durasi ini karena ada retry dan kondisi jaringan berbeda.

| Metode | Iklan | VIN terisi | VIN kosong | Rata-rata USD | Median USD |
|---|---:|---:|---:|---:|---:|
| A | 281.104 | 165.862 | 115.242 | 18.171,32 | 12.995 |
| B | 200.029 | 84.787 | 115.242 | 15.640,82 | 10.990 |
| C | 200.200 | 84.958 | 115.242 | 15.646,87 | 10.990 |

B menyimulasikan aturan Mas Maman pada Silver yang sama. C mempertahankan 171 kelompok tambahan. A dikurangi C menghasilkan 80.904 iklan valid yang tersisih. Angka 84.239 di Check-V4 menghitung tambahan pada seluruh Silver, termasuk yang gagal. VIN kosong menjadi 57,56% setelah seleksi C dari 41,00% sebelumnya.

14.347 iklan gagal sedikitnya satu aturan. Ada 10.361 masalah harga, 4.375 odometer dan 26 tahun. Selisih 415 antara 14.762 pelanggaran dan 14.347 iklan tidak menunjukkan jumlah pasti iklan dengan beberapa kesalahan.

Periode iklan 30 September–3 November 2026 UTC. September, Oktober dan November masing-masing memiliki 5.363, 257.697 dan 18.044 iklan valid. Total 281.104. Grafik mingguan membandingkan empat pekan penuh di dalam periode observasi.

Dua run lengkap mendahului patch VIN. Patch diuji di PostgreSQL secara terpisah dan empat tab V4.2 tampil di Metabase. Pemasangan bersih dari repo final belum diuji end-to-end.

## Pemulihan FINAL pada 19 Desember

Berdasarkan keluaran PowerShell dari laptop demo, salinan PostgreSQL, MinIO dan Metabase lolos perbandingan file. Setelah startup, PostgreSQL mengembalikan satu snapshot dan 295.451 baris per layer, 281.104 iklan valid, 200.200 hasil metode C serta monthly_reconciled = 1. Pemeriksaan kesehatan Metabase lulus. Tim mengonfirmasi tampilan tersedia. Riwayat DAG memakai nama medallion_vehicles_v4. Pemulihan memakai volume berisi data sebelumnya. Uji instalasi dari nol tetap terpisah.
