"""
Validate the downloaded Craigslist Vehicles CSV before Bronze ingestion.

Checks performed:
1. File exists and is not empty.
2. CSV can be read and has the required columns.
3. No duplicate column names.
4. CSV can be scanned in chunks without parsing errors.
5. Reports row-level quality observations for id, url, posting_date,
   price, year, and odometer.

Important:
- Missing/invalid business values are reported, not automatically rejected.
  Silver is responsible for applying the agreed hard-reject and soft-flag rules.
- This script scans in chunks to avoid loading the entire CSV into memory.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from collections import Counter
from pathlib import Path
from typing import Any

import pandas as pd

# Load .env when python-dotenv is installed; container/shell env vars take precedence.
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass


DEFAULT_CSV_PATH = os.getenv(
    "VEHICLES_CSV_PATH",
    "data/vehicles.csv",
)

REQUIRED_COLUMNS = {
    "id",
    "url",
    "posting_date",
}

OPTIONAL_QUALITY_COLUMNS = {
    "price",
    "year",
    "odometer",
}

CHUNK_SIZE = int(os.getenv("VALIDATION_CHUNK_SIZE", "50000"))

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def _is_blank(series: pd.Series) -> pd.Series:
    """Return True for null or whitespace-only values."""
    return series.isna() | series.astype("string").str.strip().eq("")


def _numeric_values(series: pd.Series) -> pd.Series:
    """Convert common numeric text values; unparseable values become NaN."""
    cleaned = (
        series.astype("string")
        .str.strip()
        .str.replace(r"[$,]", "", regex=True)
    )
    return pd.to_numeric(cleaned, errors="coerce")


def validate_source(
    csv_path: str | Path = DEFAULT_CSV_PATH,
    chunk_size: int = CHUNK_SIZE,
) -> dict[str, Any]:
    """
    Validate CSV structure and scan basic data quality.

    Returns a JSON-serializable validation report.
    Raises ValueError/FileNotFoundError for structural or file-level failures.
    """
    path = Path(csv_path).expanduser()

    if not path.exists():
        raise FileNotFoundError(f"File dataset tidak ditemukan: {path}")

    if not path.is_file():
        raise ValueError(f"Path bukan file: {path}")

    file_size = path.stat().st_size
    if file_size == 0:
        raise ValueError("File dataset kosong (0 bytes).")

    if chunk_size <= 0:
        raise ValueError("chunk_size harus lebih besar dari 0.")

    logger.info("Memulai validasi: %s", path.resolve())

    # Read header only, preserving original source column names.
    header = pd.read_csv(path, nrows=0)
    columns = list(header.columns)

    if not columns:
        raise ValueError("CSV tidak memiliki header/kolom.")

    duplicate_columns = [
        name for name, count in Counter(columns).items() if count > 1
    ]
    if duplicate_columns:
        raise ValueError(
            f"CSV memiliki nama kolom duplikat: {duplicate_columns}"
        )

    missing_required = sorted(REQUIRED_COLUMNS - set(columns))
    if missing_required:
        raise ValueError(
            "Struktur CSV tidak sesuai. Kolom wajib tidak ditemukan: "
            f"{missing_required}"
        )

    missing_quality_columns = sorted(OPTIONAL_QUALITY_COLUMNS - set(columns))

    # Counters are accumulated chunk-by-chunk.
    total_rows = 0
    blank_counts = {
        "id": 0,
        "url": 0,
        "posting_date": 0,
    }
    invalid_counts = {
        "id_not_integer": 0,
        "posting_date_unparseable": 0,
    }

    numeric_invalid_counts = {
        "price_unparseable": 0,
        "year_unparseable": 0,
        "odometer_unparseable": 0,
    }

    try:
        chunks = pd.read_csv(
            path,
            dtype="string",
            chunksize=chunk_size,
            low_memory=False,
            on_bad_lines="error",
        )

        for chunk_number, chunk in enumerate(chunks, start=1):
            total_rows += len(chunk)

            # Required-field observations.
            for column in ("id", "url", "posting_date"):
                blank_counts[column] += int(_is_blank(chunk[column]).sum())

            id_values = chunk["id"].astype("string").str.strip()
            id_present = ~_is_blank(chunk["id"])
            invalid_counts["id_not_integer"] += int(
                (id_present & ~id_values.str.fullmatch(r"[0-9]+", na=False)).sum()
            )

            posting_values = chunk["posting_date"].astype("string").str.strip()
            posting_present = ~_is_blank(chunk["posting_date"])
            parsed_dates = pd.to_datetime(
                posting_values.where(posting_present),
                errors="coerce",
                utc=True,
            )
            invalid_counts["posting_date_unparseable"] += int(
                (posting_present & parsed_dates.isna()).sum()
            )

            # Optional numeric columns are quality observations only.
            if "price" in chunk.columns:
                price_present = ~_is_blank(chunk["price"])
                price_num = _numeric_values(chunk["price"])
                numeric_invalid_counts["price_unparseable"] += int(
                    (price_present & price_num.isna()).sum()
                )

            if "year" in chunk.columns:
                year_present = ~_is_blank(chunk["year"])
                year_num = _numeric_values(chunk["year"])
                numeric_invalid_counts["year_unparseable"] += int(
                    (year_present & year_num.isna()).sum()
                )

            if "odometer" in chunk.columns:
                odo_present = ~_is_blank(chunk["odometer"])
                odo_num = _numeric_values(chunk["odometer"])
                numeric_invalid_counts["odometer_unparseable"] += int(
                    (odo_present & odo_num.isna()).sum()
                )

            logger.info(
                "Chunk %s selesai; total baris diperiksa: %s",
                chunk_number,
                total_rows,
            )

    except pd.errors.EmptyDataError as exc:
        raise ValueError("CSV tidak memiliki data yang dapat dibaca.") from exc
    except pd.errors.ParserError as exc:
        raise ValueError(f"Format CSV bermasalah: {exc}") from exc

    if total_rows == 0:
        raise ValueError("CSV memiliki header tetapi tidak memiliki baris data.")

    report: dict[str, Any] = {
        "status": "passed",
        "file": str(path.resolve()),
        "file_size_bytes": file_size,
        "total_rows_scanned": total_rows,
        "total_columns": len(columns),
        "columns": columns,
        "required_columns": sorted(REQUIRED_COLUMNS),
        "missing_optional_quality_columns": missing_quality_columns,
        "blank_required_values": blank_counts,
        "invalid_required_values": invalid_counts,
        "invalid_optional_numeric_values": numeric_invalid_counts,
        "notes": [
            "Row-level quality issues are reported, not treated as file-level failure.",
            "Silver transformation should apply hard-reject and soft-flag rules.",
        ],
    }

    logger.info(
        "Validasi selesai. Rows=%s, columns=%s",
        total_rows,
        len(columns),
    )
    logger.info(
        "Blank required values: %s",
        json.dumps(blank_counts, ensure_ascii=False),
    )
    logger.info(
        "Invalid required values: %s",
        json.dumps(invalid_counts, ensure_ascii=False),
    )

    return report


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Validate Craigslist Vehicles source CSV."
    )
    parser.add_argument(
        "--file",
        default=DEFAULT_CSV_PATH,
        help=f"Path CSV input (default: {DEFAULT_CSV_PATH})",
    )
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=CHUNK_SIZE,
        help=f"Rows per validation chunk (default: {CHUNK_SIZE})",
    )
    parser.add_argument(
        "--report",
        default=None,
        help="Optional path to save the JSON validation report.",
    )
    args = parser.parse_args()

    report = validate_source(args.file, args.chunk_size)
    output = json.dumps(report, indent=2, ensure_ascii=False)
    print(output)

    if args.report:
        report_path = Path(args.report)
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(output + "\n", encoding="utf-8")
        logger.info("Validation report disimpan: %s", report_path.resolve())


if __name__ == "__main__":
    main()
