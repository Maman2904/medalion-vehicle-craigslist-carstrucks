"""Centralized configuration for the Medallion Vehicles project.

Configuration is loaded from environment variables. A project-root .env file
is loaded when python-dotenv is installed. Environment variables already set
by the shell, Docker, or Airflow take precedence over values in .env.

Example:
    from config.settings import get_settings

    settings = get_settings()
    print(settings.postgres.host)
    print(settings.data_dir)
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from sqlalchemy.engine import URL


# Project root is the parent directory of config/.
PROJECT_ROOT = Path(__file__).resolve().parents[1]

# Load .env from the project root. Existing environment variables are not
# overwritten, which allows Docker/Airflow runtime settings to take precedence.
load_dotenv(PROJECT_ROOT / ".env")


def _env_bool(name: str, default: bool = False) -> bool:
    """Read a boolean environment variable safely."""
    value = os.getenv(name)
    if value is None:
        return default

    normalized = value.strip().lower()
    if normalized in {"1", "true", "yes", "y", "on"}:
        return True
    if normalized in {"0", "false", "no", "n", "off"}:
        return False

    raise ValueError(
        f"Environment variable {name} harus bernilai true/false, "
        f"yes/no, atau 1/0; nilai diterima: {value!r}"
    )


def _env_int(name: str, default: int, minimum: Optional[int] = None) -> int:
    """Read and validate an integer environment variable."""
    raw_value = os.getenv(name, str(default))
    try:
        value = int(raw_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            f"Environment variable {name} harus berupa integer: {raw_value!r}"
        ) from exc

    if minimum is not None and value < minimum:
        raise ValueError(
            f"Environment variable {name} minimal bernilai {minimum}."
        )
    return value


def _env_path(name: str, default: Path) -> Path:
    """Resolve a path relative to the project root unless it is absolute."""
    raw_value = os.getenv(name)
    candidate = Path(raw_value).expanduser() if raw_value else default

    if not candidate.is_absolute():
        candidate = PROJECT_ROOT / candidate

    return candidate.resolve()


@dataclass(frozen=True)
class PostgresSettings:
    """PostgreSQL connection settings."""

    host: str
    port: int
    database: str
    user: str
    password: str

    def sqlalchemy_url(self) -> URL:
        """Return a SQLAlchemy URL without manually concatenating credentials."""
        return URL.create(
            drivername="postgresql+psycopg2",
            username=self.user,
            password=self.password,
            host=self.host,
            port=self.port,
            database=self.database,
        )

    def missing_required(self) -> list[str]:
        """Return required settings that have not been supplied."""
        required = {
            "PGHOST": self.host,
            "PGDATABASE": self.database,
            "PGUSER": self.user,
            "PGPASSWORD": self.password,
        }
        return [name for name, value in required.items() if not value]


@dataclass(frozen=True)
class MinioSettings:
    """Optional MinIO object-storage settings."""

    enabled: bool
    endpoint: str
    access_key: str
    secret_key: str
    bucket: str
    secure: bool


@dataclass(frozen=True)
class Settings:
    """Application-wide settings."""

    project_root: Path
    data_dir: Path
    csv_path: Path
    sql_dir: Path
    chunk_size: int
    log_level: str
    postgres: PostgresSettings
    minio: MinioSettings


def get_settings() -> Settings:
    """Build settings from the current environment."""
    data_dir = _env_path("DATA_DIR", PROJECT_ROOT / "data")

    csv_default = data_dir / "vehicles.csv"
    csv_path = _env_path("VEHICLES_CSV_PATH", csv_default)

    sql_dir = _env_path("VEHICLES_SQL_DIR", PROJECT_ROOT / "sql")

    # VEHICLES_CHUNK_SIZE is the canonical name used by the ingestion script.
    # CHUNK_SIZE is retained as a fallback for the original project .env file.
    chunk_size_raw = os.getenv(
        "VEHICLES_CHUNK_SIZE",
        os.getenv("CHUNK_SIZE", "25000"),
    )
    try:
        chunk_size = int(chunk_size_raw)
    except ValueError as exc:
        raise ValueError(
            "VEHICLES_CHUNK_SIZE/CHUNK_SIZE harus berupa integer."
        ) from exc
    if chunk_size < 1:
        raise ValueError("VEHICLES_CHUNK_SIZE harus lebih besar dari 0.")

    postgres = PostgresSettings(
        host=os.getenv("PGHOST", "localhost"),
        port=_env_int("PGPORT", 5432, minimum=1),
        database=os.getenv("PGDATABASE", "medallion_vehicles"),
        user=os.getenv("PGUSER", "vehicles_app"),
        password=os.getenv("PGPASSWORD", ""),
    )

    minio = MinioSettings(
        enabled=_env_bool("USE_MINIO", False),
        endpoint=os.getenv("MINIO_ENDPOINT", "localhost:9000"),
        access_key=os.getenv("MINIO_ACCESS_KEY", "minioadmin"),
        secret_key=os.getenv("MINIO_SECRET_KEY", ""),
        bucket=os.getenv("MINIO_BUCKET", "raw-archive"),
        secure=_env_bool("MINIO_SECURE", False),
    )

    return Settings(
        project_root=PROJECT_ROOT,
        data_dir=data_dir,
        csv_path=csv_path,
        sql_dir=sql_dir,
        chunk_size=chunk_size,
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        postgres=postgres,
        minio=minio,
    )


# Convenience instance for scripts that prefer module-level configuration.
# Use get_settings() instead when tests need to reload after changing env vars.
settings = get_settings()
