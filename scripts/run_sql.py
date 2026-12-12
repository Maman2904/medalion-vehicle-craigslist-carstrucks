"""
Execute SQL transformation files against PostgreSQL.

This utility is intended for the Medallion Vehicles project. It supports:
- Executing one SQL file.
- Executing multiple SQL files in an explicit order.
- Listing available SQL files.
- Dry-run mode to inspect the selected SQL without executing it.

Configuration:
    PGHOST
    PGPORT (optional; default 5432)
    PGDATABASE
    PGUSER
    PGPASSWORD
    VEHICLES_SQL_DIR (optional; default: ./sql)

Examples:
    python scripts/run_sql.py --list
    python scripts/run_sql.py --file sql/04_transform_silver.sql
    python scripts/run_sql.py --files 04_transform_silver.sql 06_build_gold.sql
    python scripts/run_sql.py --file sql/04_transform_silver.sql --dry-run

Security:
- Credentials are read from environment variables (or .env via python-dotenv).
- Never hardcode passwords or commit .env to Git.

Note:
- This script executes SQL in PostgreSQL. It does not perform CSV ingestion.
- Run schema/table creation scripts before transformation scripts.
"""

from __future__ import annotations

import argparse
import logging
import os
import re
from pathlib import Path
from typing import Iterable

from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL


BASE_DIR = Path(__file__).resolve().parents[1]
DEFAULT_SQL_DIR = Path(os.getenv("VEHICLES_SQL_DIR", BASE_DIR / "sql"))

# Load .env when python-dotenv is installed. Environment variables supplied by
# Airflow/container runtime take precedence.
try:
    from dotenv import load_dotenv
    load_dotenv(BASE_DIR / ".env")
except ImportError:
    pass

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger(__name__)


def create_postgres_engine():
    """Create SQLAlchemy engine from environment variables."""
    required = ("PGHOST", "PGDATABASE", "PGUSER", "PGPASSWORD")
    missing = [name for name in required if not os.getenv(name)]
    if missing:
        raise EnvironmentError(
            f"PostgreSQL environment variables belum diatur: {missing}"
        )

    url = URL.create(
        "postgresql+psycopg2",
        username=os.environ["PGUSER"],
        password=os.environ["PGPASSWORD"],
        host=os.environ["PGHOST"],
        port=int(os.getenv("PGPORT", "5432")),
        database=os.environ["PGDATABASE"],
    )

    return create_engine(url, pool_pre_ping=True)


def resolve_sql_file(filename: str | Path, sql_dir: Path = DEFAULT_SQL_DIR) -> Path:
    """
    Resolve a SQL filename safely.

    A bare filename is resolved inside sql_dir. A relative or absolute path is
    accepted only if it resolves inside sql_dir, preventing accidental execution
    of unrelated SQL files.
    """
    candidate = Path(filename)

    if not candidate.is_absolute():
        # Prefer the path as supplied if it exists, otherwise treat it as a
        # filename relative to the configured SQL directory.
        if candidate.exists():
            resolved = candidate.resolve()
        else:
            resolved = (sql_dir / candidate).resolve()
    else:
        resolved = candidate.resolve()

    allowed_root = sql_dir.resolve()
    try:
        resolved.relative_to(allowed_root)
    except ValueError as exc:
        raise ValueError(
            f"SQL file harus berada di dalam folder {allowed_root}: {resolved}"
        ) from exc

    if not resolved.exists() or not resolved.is_file():
        raise FileNotFoundError(f"SQL file tidak ditemukan: {resolved}")

    if resolved.suffix.lower() != ".sql":
        raise ValueError(f"File harus berekstensi .sql: {resolved}")

    return resolved


def validate_sql_content(sql: str, file_path: Path) -> str:
    """Basic guard against empty SQL files."""
    if not sql.strip():
        raise ValueError(f"SQL file kosong: {file_path}")
    return sql


def execute_sql_file(
    filename: str | Path,
    sql_dir: Path = DEFAULT_SQL_DIR,
    dry_run: bool = False,
) -> dict:
    """
    Execute a SQL script in a transaction.

    PostgreSQL DDL and DML in the supplied project scripts can be run inside
    a transaction. Avoid putting commands that cannot run inside a transaction
    (for example CREATE INDEX CONCURRENTLY) in these files.
    """
    sql_path = resolve_sql_file(filename, sql_dir)
    sql = validate_sql_content(
        sql_path.read_text(encoding="utf-8"),
        sql_path,
    )

    if dry_run:
        logger.info("DRY RUN: SQL tidak dieksekusi: %s", sql_path)
        return {
            "status": "dry_run",
            "file": str(sql_path),
            "sql_characters": len(sql),
        }

    engine = create_postgres_engine()
    try:
        logger.info("Menjalankan SQL: %s", sql_path.name)
        with engine.begin() as connection:
            connection.execute(text(sql))

        logger.info("Berhasil menjalankan: %s", sql_path.name)
        return {
            "status": "success",
            "file": str(sql_path),
            "sql_characters": len(sql),
        }
    except Exception:
        logger.exception("Gagal menjalankan SQL: %s", sql_path)
        raise
    finally:
        engine.dispose()


def list_sql_files(sql_dir: Path = DEFAULT_SQL_DIR) -> list[Path]:
    """Return SQL files in the configured SQL directory, sorted by filename."""
    if not sql_dir.exists():
        raise FileNotFoundError(f"Folder SQL tidak ditemukan: {sql_dir}")
    return sorted(sql_dir.glob("*.sql"))


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Execute Medallion Vehicles SQL scripts on PostgreSQL."
    )

    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--file",
        help="Execute one SQL file (filename or path inside sql folder).",
    )
    group.add_argument(
        "--files",
        nargs="+",
        help="Execute multiple SQL files in the order provided.",
    )
    group.add_argument(
        "--list",
        action="store_true",
        help="List SQL files available in the configured SQL folder.",
    )

    parser.add_argument(
        "--sql-dir",
        default=str(DEFAULT_SQL_DIR),
        help=f"SQL folder (default: {DEFAULT_SQL_DIR})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate and show selected files without executing SQL.",
    )

    args = parser.parse_args()
    sql_dir = Path(args.sql_dir).expanduser().resolve()

    if args.list:
        files = list_sql_files(sql_dir)
        if not files:
            print(f"Tidak ada file .sql di {sql_dir}")
        else:
            print(f"SQL files in {sql_dir}:")
            for file in files:
                print(f"- {file.name}")
        return

    selected_files: Iterable[str] = (
        [args.file] if args.file else args.files
    )

    for filename in selected_files:
        result = execute_sql_file(
            filename=filename,
            sql_dir=sql_dir,
            dry_run=args.dry_run,
        )
        print(result)


if __name__ == "__main__":
    main()
