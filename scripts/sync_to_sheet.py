import time
import pandas as pd
from sqlalchemy import create_engine
import gspread

# 1. Konfigurasi Database PostgreSQL (Docker)
DB_URI = "postgresql+psycopg://airflow:airflow@127.0.0.1:5433/medallion_vehicles"
engine = create_engine(DB_URI)

# 2. Daftar View Data Mart yang akan dikirim ke Google Sheets
VIEWS_TO_SYNC = [
    "mart.vw_vehicle_kpi",
    "mart.vw_vehicle_by_state",
    "mart.vw_vehicle_by_make",
    "mart.vw_vehicle_by_year",
]

# 3. Koneksi ke Google Sheets (otomatis mengurus scopes & kredensial)
gc = gspread.service_account(filename="credentials.json")

# Buka Spreadsheet berdasarkan namanya
SPREADSHEET_NAME = "vehicle_datamart"
sh = gc.open(SPREADSHEET_NAME)

def sync_views():
    for view_name in VIEWS_TO_SYNC:
        try:
            print(f"Membaca view: {view_name}...")
            df = pd.read_sql(f"SELECT * FROM {view_name}", engine)

             # Konversi kolom datetime/Timestamp & objek tanggal menjadi string agar bisa dikirim ke Sheets
            for col in df.columns:
                if pd.api.types.is_datetime64_any_dtype(df[col]):
                    df[col] = df[col].dt.strftime("%Y-%m-%d %H:%M:%S")
                elif df[col].dtype == "object":
                    df[col] = df[col].apply(
                        lambda x: str(x) if hasattr(x, "isoformat") else (float(x) if type(x).__name__ == "Decimal" else x)
                    )
            
            # Ganti nilai NaN/Null agar tidak error saat dikirim ke Google Sheets
            df = df.fillna("")

            # Cari atau buat tab (worksheet) sesuai nama view
            try:
                worksheet = sh.worksheet(view_name)
            except gspread.WorksheetNotFound:
                worksheet = sh.add_worksheet(title=view_name, rows="1000", cols="20")

            # Bersihkan isi lama & tulis data baru beserta header
            worksheet.clear()
            data_to_write = [df.columns.values.tolist()] + df.values.tolist()
            worksheet.update(range_name="A1", values=data_to_write)
            
            print(f"Berhasil sync {view_name} ({len(df)} baris).")
        except Exception as e:
            print(f"Gagal sync {view_name}: {e}")

if __name__ == "__main__":
    print("Memulai sinkronisasi Data Mart ke Google Sheets...")
    sync_views()
    print("Sinkronisasi selesai.")