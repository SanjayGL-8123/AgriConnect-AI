-- AgriConnect AI PostgreSQL Schema Reference (matches SQLAlchemy models in backend/app/models/entities.py)
-- Tables are also initialized automatically on startup via SQLAlchemy Base.metadata.create_all().

CREATE TABLE IF NOT EXISTS users (
    id SERIAL PRIMARY KEY,
    phone VARCHAR(20) UNIQUE NOT NULL,
    email VARCHAR(120) UNIQUE,
    name VARCHAR(120) NOT NULL,
    role VARCHAR(32) NOT NULL,
    password_hash VARCHAR(255),
    preferred_language VARCHAR(10) NOT NULL DEFAULT 'kn',
    is_verified BOOLEAN NOT NULL DEFAULT FALSE,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    phone_verified BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS ix_users_role ON users(role);
