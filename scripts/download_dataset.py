"""
Download Craigslist Vehicles dataset from Kaggle.

Dataset:
    austinreese/craigslist-carstrucks-data

Expected output:
    data/vehicles.csv (or VEHICLES_CSV_PATH if configured)

Kaggle authentication:
    Configure Kaggle credentials for the OS user running this script.
    Recommended: use KAGGLE_USERNAME/KAGGLE_KEY environment variables or
    a mounted ~/.kaggle/kaggle.json. Never commit credentials to Git.
"""

from __future__ import annotations

import os
import shutil
import logging
from pathlib import Path

import kagglehub
import pandas as pd

# Load .env when python-dotenv is installed; container/shell env vars take precedence.
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass


DATASET = os.getenv(
    "KAGGLE_DATASET",
    "austinreese/craigslist-carstrucks-data",
)

OUTPUT_PATH = Path(
    os.getenv("VEHICLES_CSV_PATH", "data/vehicles.csv")
).expanduser()

LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

logging.basicConfig(
    level=LOG_LEVEL,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def download_dataset() -> Path:
    """
    Download the Kaggle dataset and copy vehicles.csv to OUTPUT_PATH.

    Returns:
        Path to the downloaded CSV file.

    Raises:
        FileNotFoundError: if vehicles.csv is absent from the downloaded dataset.
        RuntimeError: if the resulting CSV is empty or cannot be validated.
    """
    OUTPUT_PATH.parent.mkdir(parents=True, exist_ok=True)

    logger.info("Downloading Kaggle dataset: %s", DATASET)
    dataset_dir = Path(kagglehub.dataset_download(DATASET))

    csv_candidates = sorted(dataset_dir.rglob("vehicles.csv"))
    if not csv_candidates:
        raise FileNotFoundError(
            f"File vehicles.csv tidak ditemukan di hasil download: {dataset_dir}"
        )

    source_file = csv_candidates[0]
    logger.info("Source CSV found: %s", source_file)

    # Copy to a predictable project path so Airflow and downstream scripts
    # can reference the same file location.
    if source_file.resolve() != OUTPUT_PATH.resolve():
        shutil.copy2(source_file, OUTPUT_PATH)

    if not OUTPUT_PATH.exists():
        raise FileNotFoundError(f"File output tidak ditemukan: {OUTPUT_PATH}")

    file_size = OUTPUT_PATH.stat().st_size
    if file_size == 0:
        raise RuntimeError("File vehicles.csv kosong (0 bytes).")

    # Read only the header and a small sample; do not load the full dataset
    # into memory just to verify the download.
    columns = set(pd.read_csv(OUTPUT_PATH, nrows=0).columns)
    required_columns = {"id", "url", "posting_date"}
    missing_columns = required_columns - columns

    if missing_columns:
        raise RuntimeError(
            "Struktur CSV tidak sesuai. Kolom wajib tidak ditemukan: "
            f"{sorted(missing_columns)}"
        )

    sample = pd.read_csv(OUTPUT_PATH, nrows=5, low_memory=False)
    if sample.empty:
        raise RuntimeError("CSV berhasil diunduh tetapi tidak memiliki data.")

    logger.info("Download completed successfully.")
    logger.info("Output file : %s", OUTPUT_PATH.resolve())
    logger.info("File size   : %.2f MB", file_size / (1024 * 1024))
    logger.info("Column count: %d", len(columns))

    return OUTPUT_PATH


if __name__ == "__main__":
    downloaded_file = download_dataset()
    print(f"Dataset tersedia di: {downloaded_file.resolve()}")
