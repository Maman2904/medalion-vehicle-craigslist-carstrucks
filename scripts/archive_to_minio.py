"""
Archive the original Craigslist Vehicles CSV to MinIO.

Purpose:
- Keep an immutable copy of the source file for traceability and reprocessing.
- Store each Airflow run under a unique batch_id object path.
- Verify that the uploaded object exists and has the expected size.

MinIO is object storage for raw-file retention. It is NOT a replacement for
PostgreSQL backups.

Required environment variables:
    MINIO_ENDPOINT       e.g. localhost:9000
    MINIO_ACCESS_KEY
    MINIO_SECRET_KEY

Optional environment variables:
    MINIO_BUCKET         default: raw-archive
    MINIO_SECURE         default: false
    VEHICLES_CSV_PATH    default: data/vehicles.csv

Usage:
    python scripts/archive_to_minio.py \
        --file data/vehicles.csv \
        --batch-id 2026-12-08T120000Z

For Airflow, import archive_to_minio() and pass the file path and a stable
batch ID generated from the DAG run. A retry with the same batch ID overwrites
the same object key rather than creating another archive object.
"""

from __future__ import annotations

import argparse
import hashlib
import logging
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from minio import Minio
from minio.error import S3Error

# Load .env when python-dotenv is installed; container/shell env vars take precedence.
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parents[1] / ".env")
except ImportError:
    pass


DEFAULT_FILE = os.getenv("VEHICLES_CSV_PATH", "data/vehicles.csv")
DEFAULT_BUCKET = os.getenv("MINIO_BUCKET", "raw-archive")

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def _required_env(name: str) -> str:
    value = os.getenv(name)
    if not value:
        raise EnvironmentError(
            f"Environment variable {name} belum diatur."
        )
    return value


def create_minio_client() -> Minio:
    """Create a MinIO client using environment-based credentials."""
    endpoint = _required_env("MINIO_ENDPOINT")
    access_key = _required_env("MINIO_ACCESS_KEY")
    secret_key = _required_env("MINIO_SECRET_KEY")
    secure = os.getenv("MINIO_SECURE", "false").strip().lower() == "true"

    return Minio(
        endpoint,
        access_key=access_key,
        secret_key=secret_key,
        secure=secure,
    )


def calculate_sha256(file_path: Path, block_size: int = 1024 * 1024) -> str:
    """Calculate SHA-256 incrementally without reading the whole file at once."""
    digest = hashlib.sha256()
    with file_path.open("rb") as file_obj:
        for block in iter(lambda: file_obj.read(block_size), b""):
            digest.update(block)
    return digest.hexdigest()


def ensure_bucket(client: Minio, bucket_name: str) -> None:
    """Create the target bucket if it does not exist."""
    if not client.bucket_exists(bucket_name):
        logger.info("Bucket '%s' belum ada. Membuat bucket...", bucket_name)
        client.make_bucket(bucket_name)


def archive_to_minio(
    file_path: str | Path = DEFAULT_FILE,
    batch_id: str | None = None,
    bucket_name: str = DEFAULT_BUCKET,
) -> dict[str, Any]:
    """
    Upload a raw CSV file to MinIO and verify the uploaded object.

    Object key format:
      craigslist_vehicles/ingestion_date=YYYY-MM-DD/
      batch_id=<batch_id>/vehicles.csv

    Args:
        file_path: local path to the source CSV.
        batch_id: stable ID for the ingestion batch. If omitted, a UUID-like
                  timestamp/hash ID is generated for a manual run.
        bucket_name: MinIO bucket.

    Returns:
        Dictionary containing bucket, object_name, file_size, and sha256.
    """
    path = Path(file_path).expanduser()

    if not path.exists():
        raise FileNotFoundError(f"File sumber tidak ditemukan: {path}")
    if not path.is_file():
        raise ValueError(f"Path bukan file: {path}")
    if path.stat().st_size == 0:
        raise ValueError(f"File sumber kosong: {path}")
    if not bucket_name:
        raise ValueError("Nama bucket tidak boleh kosong.")

    if batch_id is None:
        batch_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")

    # Keep object paths predictable and safe.
    safe_batch_id = "".join(
        char if char.isalnum() or char in "-_." else "_" for char in batch_id
    )
    if not safe_batch_id:
        raise ValueError("batch_id tidak valid.")

    client = create_minio_client()
    ensure_bucket(client, bucket_name)

    ingestion_date = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    object_name = (
        "craigslist_vehicles/"
        f"ingestion_date={ingestion_date}/"
        f"batch_id={safe_batch_id}/vehicles.csv"
    )

    file_size = path.stat().st_size
    sha256 = calculate_sha256(path)

    logger.info("Mengunggah file %s ke MinIO...", path)
    logger.info("Target: %s/%s", bucket_name, object_name)

    try:
        client.fput_object(
            bucket_name,
            object_name,
            str(path),
            content_type="text/csv",
            metadata={
                "batch-id": safe_batch_id,
                "source-filename": path.name,
                "sha256": sha256,
            },
        )

        # Verify object metadata after upload.
        stat = client.stat_object(bucket_name, object_name)
        if stat.size != file_size:
            raise RuntimeError(
                "Ukuran file setelah upload tidak cocok: "
                f"local={file_size}, remote={stat.size}"
            )

    except S3Error as exc:
        logger.exception("MinIO gagal menyimpan object.")
        raise RuntimeError(
            f"Gagal mengarsipkan file ke MinIO: {exc}"
        ) from exc

    result = {
        "status": "uploaded",
        "bucket": bucket_name,
        "object_name": object_name,
        "object_uri": f"s3-compatible://{bucket_name}/{object_name}",
        "file_name": path.name,
        "file_size_bytes": file_size,
        "sha256": sha256,
        "batch_id": safe_batch_id,
    }

    logger.info("Archive berhasil dan ukuran object sudah diverifikasi.")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Archive vehicles.csv to MinIO."
    )
    parser.add_argument(
        "--file",
        default=DEFAULT_FILE,
        help=f"Path CSV input (default: {DEFAULT_FILE})",
    )
    parser.add_argument(
        "--batch-id",
        default=None,
        help="Stable batch ID; use the same ID for retries.",
    )
    parser.add_argument(
        "--bucket",
        default=DEFAULT_BUCKET,
        help=f"MinIO bucket (default: {DEFAULT_BUCKET})",
    )
    args = parser.parse_args()

    result = archive_to_minio(
        file_path=args.file,
        batch_id=args.batch_id,
        bucket_name=args.bucket,
    )

    for key, value in result.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
