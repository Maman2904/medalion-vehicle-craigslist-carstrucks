# Alur presentasi lima menit

| Waktu | Pesan utama untuk slide | Bukti yang ditampilkan |
|---|---|---|
| 0.00–0.30 | Apakah median harga berubah jika satu kendaraan muncul berkali-kali? | Tab Ringkasan, 295.451 ID |
| 0.30–1.10 | Airflow membawa data Kaggle ke PostgreSQL dan mengarsipkan CSV di MinIO. | Diagram README dan Graph lima task |
| 1.10–1.50 | File identik memakai ulang batch. | Dua entri lengkap di evidence/runs.json, 295.451 lalu 0 insert |
| 1.50–2.30 | Sebanyak 95,14% iklan lolos tiga aturan. | Tab Kualitas data, 14.347 iklan gagal |
| 2.30–3.05 | Perbandingan pasar membutuhkan cakupan waktu yang setara. | Empat pekan penuh di Analisis pasar, bulan tepi parsial |
| 3.05–4.30 | Seleksi per VIN mengubah median dari USD 12.995 menjadi USD 10.990. | Tabel A/B/C dan 171 kelompok tambahan |
| 4.30–5.00 | Pilih unit sesuai pertanyaan bisnis. | Keterbatasan VIN dan harga penawaran |

**Pembuka.** “Kalau mobil yang sama diiklankan tiga kali, berapa kali harganya seharusnya masuk ke perhitungan? Kami menguji pertanyaan itu dengan dua ratus delapan puluh satu ribu lebih iklan yang lolos validasi.”

**Penutup.** “Untuk membaca aktivitas iklan, kami menghitung setiap ID. Untuk mengurangi bobot iklan berulang, kami memilih iklan valid terbaru per VIN terisi. Karena 115.242 iklan tidak punya VIN, kami belum bisa menghitung jumlah kendaraan unik secara pasti.”

## Antisipasi pertanyaan

- Mengapa median turun 15,43%? Komposisi sampel berubah ketika 80.904 iklan valid dikeluarkan dari analisis C. Tidak ada kesimpulan kausal tentang perubahan harga dari waktu ke waktu.
- Mengapa 171 kelompok kembali? Jika iklan terbaru gagal, metode C masih bisa mengambil iklan lama yang valid.
- Bagaimana kalau Kaggle gagal? Airflow mencoba ulang. Tunjukkan riwayat run sukses saat demo. Jangan bergantung pada unduhan langsung.
- Apakah seluruh run sukses? Satu percobaan awal terputus. Dua run berikutnya menyelesaikan lima task masing-masing, salah satunya setelah retry.
- Apakah tiap ID mobil unik? ID mengacu pada iklan. Nomor VIN juga bisa kosong atau tidak sah.

Siapkan tab Airflow, objek MinIO, Metabase dan bukti lokal terlebih dahulu. Gunakan tampilan penuh dan tutup panel samping. Hindari menampilkan .env, halaman token dan log mentah.
