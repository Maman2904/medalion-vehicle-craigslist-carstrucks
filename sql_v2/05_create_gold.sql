CREATE SCHEMA IF NOT EXISTS gold;

-- 1. Dimensi Kendaraan
CREATE TABLE IF NOT EXISTS gold.dim_vehicle (
    vehicle_key BIGSERIAL PRIMARY KEY,
    manufacturer TEXT,
    model TEXT,
    model_year INT NOT NULL,
    condition TEXT,
    cylinders TEXT,
    fuel TEXT,
    transmission TEXT,
    drive TEXT,
    size TEXT,
    vehicle_type TEXT,
    paint_color TEXT,
    title_status TEXT,
    CONSTRAINT uq_dim_vehicle UNIQUE (
        manufacturer,
        model,
        model_year,
        condition,
        cylinders,
        fuel,
        transmission,
        drive,
        size,
        vehicle_type,
        paint_color,
        title_status
    )
);

-- 2. Dimensi Lokasi
CREATE TABLE IF NOT EXISTS gold.dim_location (
    location_key BIGSERIAL PRIMARY KEY,
    state TEXT,
    region TEXT,
    region_url TEXT,
    latitude DOUBLE PRECISION,
    longitude DOUBLE PRECISION,
    CONSTRAINT uq_dim_location UNIQUE (
        state,
        region,
        latitude,
        longitude
    )
);

-- 3. Dimensi Tanggal (Posting Date)
CREATE TABLE IF NOT EXISTS gold.dim_date (
    date_key INT PRIMARY KEY, -- Format: YYYYMMDD (mis. 20261219)
    full_date DATE NOT NULL UNIQUE,
    posting_year INT NOT NULL,
    posting_month INT NOT NULL,
    posting_day INT NOT NULL,
    year_month TEXT NOT NULL, -- Format: YYYY-MM
    day_of_week INT NOT NULL,
    is_weekend BOOLEAN NOT NULL
);

-- 4. Tabel Fakta Listing
CREATE TABLE IF NOT EXISTS gold.fact_listing (
    listing_id BIGINT PRIMARY KEY, -- ID asli dari Craigslist
    vehicle_key BIGINT NOT NULL REFERENCES gold.dim_vehicle (vehicle_key) ON DELETE CASCADE,
    location_key BIGINT NOT NULL REFERENCES gold.dim_location (location_key) ON DELETE CASCADE,
    date_key INT NOT NULL REFERENCES gold.dim_date (date_key) ON DELETE CASCADE,
    vin TEXT,
    url TEXT,
    price NUMERIC(12, 2) NOT NULL CHECK (price > 0),
    odometer DOUBLE PRECISION NOT NULL CHECK (odometer >= 0),
    vehicle_age_years INT,
    posting_date TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT NOW()
);

-- Index untuk mempercepat query Data Mart & filter Metabase
CREATE INDEX IF NOT EXISTS idx_fact_vehicle_key ON gold.fact_listing (vehicle_key);

CREATE INDEX IF NOT EXISTS idx_fact_location_key ON gold.fact_listing (location_key);

CREATE INDEX IF NOT EXISTS idx_fact_date_key ON gold.fact_listing (date_key);