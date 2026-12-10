CREATE TABLE IF NOT EXISTS accounts (
    id uuid PRIMARY KEY,
    email varchar(320) NOT NULL UNIQUE CHECK (email = lower(email)),
    password_hash text NOT NULL,
    full_name varchar(200) NOT NULL CHECK (length(trim(full_name)) BETWEEN 1 AND 200),
    role varchar(16) NOT NULL CHECK (role IN ('USER', 'OPERATOR', 'ADMIN')),
    email_confirmed boolean NOT NULL DEFAULT false,
    is_logged_in boolean NOT NULL DEFAULT false,
    is_blocked boolean NOT NULL DEFAULT false,
    subscription_active boolean NOT NULL DEFAULT false,
    session_hash varchar(64) UNIQUE,
    code_hash varchar(64),
    code_kind varchar(8) CHECK (code_kind IN ('confirm', 'reset')),
    code_expires bigint,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS genres (
    id uuid PRIMARY KEY,
    name varchar(100) NOT NULL UNIQUE CHECK (length(trim(name)) BETWEEN 1 AND 100),
    description varchar(500) NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS movies (
    id uuid PRIMARY KEY,
    title varchar(200) NOT NULL CHECK (length(trim(title)) BETWEEN 1 AND 200),
    description varchar(2000) NOT NULL,
    release_year smallint NOT NULL CHECK (release_year BETWEEN 1888 AND 2100),
    duration_minutes smallint NOT NULL CHECK (duration_minutes BETWEEN 1 AND 720),
    genre_id uuid NOT NULL REFERENCES genres(id) ON DELETE RESTRICT,
    age_rating smallint NOT NULL CHECK (age_rating IN (0, 6, 12, 16, 18)),
    media_url varchar(2048) NOT NULL,
    status varchar(12) NOT NULL CHECK (status IN ('DRAFT', 'PUBLISHED', 'HIDDEN')),
    paid boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at timestamptz NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS movies_catalog_idx ON movies (status, genre_id, release_year);
