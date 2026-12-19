"""One immutable stream per load. PostgreSQL owns the transaction boundary."""
import csv
import hashlib
import io
import os
import re
import tempfile
import zipfile
from contextlib import contextmanager
from pathlib import PurePosixPath
from uuid import uuid4

DEFAULT_DATASET = "austinreese/craigslist-carstrucks-data"


@contextmanager
def kaggle_stream(dataset):
    import requests
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", dataset) or ".." in dataset:
        raise ValueError("Invalid Kaggle dataset slug")
    user, key = os.getenv("KAGGLE_USERNAME"), os.getenv("KAGGLE_KEY")
    auth = (user, key) if user and key and not user.startswith("your_") else None
    url = "https://www.kaggle.com/api/v1/datasets/download/" + dataset
    with tempfile.TemporaryFile() as archive:
        with requests.get(url, stream=True, auth=auth, timeout=(15, 180)) as response:
            response.raise_for_status()
            for block in response.iter_content(1024 * 1024):
                archive.write(block)
        archive.seek(0)
        with zipfile.ZipFile(archive) as z:
            files = [n for n in z.namelist() if PurePosixPath(n).name == "vehicles.csv"]
            if len(files) != 1:
                raise ValueError("Expected one vehicles.csv in Kaggle ZIP")
            with z.open(files[0]) as stream:
                yield stream


def inspect_stream(stream):
    stream.seek(0)
    reader = io.TextIOWrapper(stream, encoding="utf-8-sig", newline="")
    try:
        headers = next(csv.reader(reader), [])
    finally:
        reader.detach()
    missing = {"id", "url", "posting_date"} - set(headers)
    if missing:
        raise ValueError("Kolom wajib tidak ditemukan: " + str(sorted(missing)))
    if len(set(headers)) != len(headers) or not all(headers):
        raise ValueError("Duplicate or empty column")
    stream.seek(0)
    sha = hashlib.sha256()
    size = 0
    for block in iter(lambda: stream.read(1024 * 1024), b""):
        size += len(block)
        sha.update(block)
    stream.seek(0)
    return headers, sha.hexdigest(), size


def archive_snapshot(client, bucket, dataset, digest, stream, size):
    from minio.error import S3Error
    path = dataset + "/sha256=" + digest + "/vehicles.csv"
    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)
    try:
        obj = client.stat_object(bucket, path)
        if obj.size != size:
            raise ValueError("Unexpected archive size")
    except S3Error as exc:
        if exc.code not in ("NoSuchKey", "NoSuchObject"):
            raise
        stream.seek(0)
        client.put_object(bucket, path, stream, size, content_type="text/csv",
                          metadata={"sha256": digest}, num_parallel_uploads=1)
    return path


def publish(db, stream, dataset, batch=None, source="vehicles.csv", archive=None):
    from psycopg2 import sql
    headers, digest, size = inspect_stream(stream)
    batch = str(batch or uuid4())
    if db.autocommit:
        raise ValueError("Disable autocommit for Bronze")
    with db, db.cursor() as cur:
        cur.execute("""INSERT INTO bronze.ingestion_manifest
            (source_dataset,file_sha256,batch_id,source_file) VALUES (%s,%s,%s,%s)
            ON CONFLICT (source_dataset,file_sha256) DO NOTHING RETURNING batch_id""",
                    (dataset, digest, batch, source))
        fresh = cur.fetchone() is not None
        if fresh:
            cur.execute("SELECT * FROM bronze.craigslist_vehicles LIMIT 0")
            allowed = {c[0] for c in cur.description} - {"batch_id","source_file","ingested_at"}
            unknown = set(headers) - allowed
            if unknown:
                raise ValueError("Unknown Bronze columns: " + str(sorted(unknown)))
            cols = sql.SQL(",").join(map(sql.Identifier, headers))
            cur.execute(sql.SQL("CREATE TEMP TABLE incoming ON COMMIT DROP AS SELECT {} FROM bronze.craigslist_vehicles WITH NO DATA").format(cols))
            stream.seek(0)
            cur.copy_expert(sql.SQL("COPY incoming ({}) FROM STDIN WITH (FORMAT CSV, HEADER TRUE, ENCODING 'UTF8')").format(cols).as_string(cur), stream)
            cur.execute(sql.SQL("""INSERT INTO bronze.craigslist_vehicles
                ({},batch_id,source_file,ingested_at) SELECT {},%s::uuid,%s,now() FROM incoming""").format(cols, cols), (batch, source))
            rows = cur.rowcount
            if rows < 1:
                raise ValueError("Empty CSV")
            cur.execute("UPDATE bronze.ingestion_manifest SET row_count=%s WHERE batch_id=%s", (rows,batch))
        else:
            cur.execute("""SELECT batch_id,row_count FROM bronze.ingestion_manifest
                WHERE source_dataset=%s AND file_sha256=%s""", (dataset,digest))
            batch, rows = cur.fetchone()
        cur.execute("SELECT count(*) FROM bronze.craigslist_vehicles WHERE batch_id=%s", (batch,))
        if rows < 1 or cur.fetchone()[0] != rows:
            raise RuntimeError("Manifest and Bronze row counts differ")
    # MinIO is separate. Retry can repair an upload after a successful DB commit.
    path = archive(dataset, digest, stream, size) if archive else None
    return dict(batch_id=str(batch), sha256=digest, inserted_rows=rows if fresh else 0,
                snapshot_rows=rows, reused=not fresh, archive=path)
