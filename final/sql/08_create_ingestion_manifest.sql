CREATE TABLE IF NOT EXISTS bronze.ingestion_manifest (
 source_dataset text NOT NULL,
 file_sha256 text NOT NULL CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
 batch_id uuid NOT NULL UNIQUE,
 source_file text NOT NULL,
 row_count bigint NOT NULL DEFAULT 0 CHECK (row_count >= 0),
 loaded_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY (source_dataset,file_sha256)
);
