from pathlib import Path
import shutil
import kagglehub
import pandas as pd

cache_path = Path(kagglehub.dataset_download("austinreese/craigslist-carstrucks-data"))
print("Folder cache Kaggle:", cache_path)

output_dir = Path("data_csv")
output_dir.mkdir(parents=True, exist_ok=True)

for csv_file in cache_path.glob("*.csv"):
  dst_file = output_dir / csv_file.name
  shutil.copy2(csv_file, dst_file)
  print("Tersimpan:", dst_file)

main_csv = output_dir / "vehicles.csv"
if main_csv.exists():
  df_sample = pd.read_csv(main_csv, nrows=1000)
  df_sample.to_csv(
      output_dir / "vehicles_sample_1000.csv", index=False, encoding="utf-8-sig"
  )
  df_sample.to_excel(output_dir / "vehicles_sample_1000.xlsx", index=False)
  print("Sampel 1.000 baris siap dibuka di Excel.")