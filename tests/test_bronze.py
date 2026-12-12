"""Unit tests for Bronze CSV validation and ingestion pre-checks.

Run from the project root:
    pytest -v tests/test_bronze.py

These tests do not require a running PostgreSQL server.
"""

from pathlib import Path
import sys

import pytest

# Add the project root so tests can import the scripts/ folder reliably.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts import ingest_bronze


def write_csv(tmp_path: Path, filename: str, content: str) -> Path:
    """Create a small CSV fixture and return its path."""
    csv_path = tmp_path / filename
    csv_path.write_text(content, encoding="utf-8")
    return csv_path


def test_validate_input_accepts_required_columns(tmp_path):
    csv_path = write_csv(
        tmp_path,
        "vehicles.csv",
        "id,url,posting_date,price\n"
        "1001,https://example.com/1001,2026-01-01,12000\n",
    )

    columns = ingest_bronze.validate_input(csv_path)

    assert columns == ["id", "url", "posting_date", "price"]


def test_validate_input_rejects_missing_file(tmp_path):
    missing_path = tmp_path / "missing.csv"

    with pytest.raises(FileNotFoundError, match="CSV tidak ditemukan"):
        ingest_bronze.validate_input(missing_path)


def test_validate_input_rejects_empty_file(tmp_path):
    csv_path = write_csv(tmp_path, "empty.csv", "")

    with pytest.raises(ValueError, match="CSV kosong"):
        ingest_bronze.validate_input(csv_path)


def test_validate_input_rejects_missing_required_columns(tmp_path):
    csv_path = write_csv(
        tmp_path,
        "missing_columns.csv",
        "id,price,year\n"
        "1001,12000,2020\n",
    )

    with pytest.raises(ValueError, match="Kolom wajib tidak ditemukan"):
        ingest_bronze.validate_input(csv_path)


def test_validate_input_requires_header_row_with_required_names(tmp_path):
    csv_path = write_csv(
        tmp_path,
        "wrong_header.csv",
        "vehicle_id,listing_url,date_posted\n"
        "1001,https://example.com/1001,2026-01-01\n",
    )

    with pytest.raises(ValueError, match="Kolom wajib tidak ditemukan"):
        ingest_bronze.validate_input(csv_path)


def test_ingest_rejects_zero_chunk_size_before_database_connection(
    tmp_path, monkeypatch
):
    csv_path = write_csv(
        tmp_path,
        "vehicles.csv",
        "id,url,posting_date\n"
        "1001,https://example.com/1001,2026-01-01\n",
    )

    def fail_if_database_is_called():
        pytest.fail("Database engine should not be created for invalid chunk size")

    monkeypatch.setattr(
        ingest_bronze,
        "create_postgres_engine",
        fail_if_database_is_called,
    )

    with pytest.raises(ValueError, match="chunk_size harus lebih besar dari 0"):
        ingest_bronze.ingest_bronze(csv_path=csv_path, chunk_size=0)


def test_ingest_rejects_invalid_batch_uuid_before_database_connection(
    tmp_path, monkeypatch
):
    csv_path = write_csv(
        tmp_path,
        "vehicles.csv",
        "id,url,posting_date\n"
        "1001,https://example.com/1001,2026-01-01\n",
    )

    def fail_if_database_is_called():
        pytest.fail("Database engine should not be created for invalid batch UUID")

    monkeypatch.setattr(
        ingest_bronze,
        "create_postgres_engine",
        fail_if_database_is_called,
    )

    with pytest.raises(ValueError):
        ingest_bronze.ingest_bronze(
            csv_path=csv_path,
            batch_id="not-a-valid-uuid",
        )
