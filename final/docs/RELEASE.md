# Pemeriksaan sebelum publikasi

Paket ini ditujukan untuk repo demo. Terapkan di folder bersih atau salinan kerja terpisah. Jangan menimpa folder demo aktif atau menyalin .env, logs, private, volume H2 dan CSV. Periksa juga riwayat repo tujuan. File yang sudah terlanjur dilacak tetap bisa ikut push meskipun ada .gitignore. Rotasi kunci Kaggle yang pernah dibagikan.

1. Jalankan python tests/release_check.py. Tes ini tidak memerlukan kredensial.
2. Gunakan branch kerja pada repo kelompok yang sudah di-clone. Periksa perbedaan dari root repo.
3. Tinjau seluruh file staged dan remote tujuan. Pastikan dataset Kaggle hanya ditautkan. Pastikan aturan atribusi dan izin distribusi kode tim.
4. Sebelum mengganti instalasi demo, uji jalur baru pada Docker terpisah sesuai SETUP.md. Pastikan dua run, tes SQL, role pembaca dan empat tab tampil.
5. Simpan keputusan push dan tag rilis untuk persetujuan tim.

```powershell
git status --short
git add -- final readme.md .github/workflows/final-offline.yml
git diff --cached --check
git diff --cached --stat
git diff --cached --name-only
git remote -v
```

## Batas rilis

Versi ini menyatukan SQL VIN dan tampilan V4.2. Installer lama, utilitas ingest alternatif, notebook, tes terkait utilitas lama dan backup tidak disertakan. Kontrak lama diganti MODEL.md. Bukti log disarikan ke JSON dan teks agregat. Verifikasi offline mencakup sintaks Python, pengujian ranking, perbandingan KPI dan tata letak simulasi. Layanan memakai beberapa image bertag latest dan password demo untuk komponen internal. Paket tidak ditujukan untuk produksi. Jangan jalankan ulang installer dashboard jika tampilan lokal sudah siap.
