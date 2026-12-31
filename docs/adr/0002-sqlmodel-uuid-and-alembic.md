# ADR 0002: SQLModel, UUID Primary Keys, and Alembic Migrations

- **Status:** Accepted
- **Date:** 2026-12-30

## Context
The schema started with integer IDs (`0001_initial`) and string actor references. Multi-environment deployments, audit correlation, and safer external identifiers benefit from UUID keys and strict foreign keys.

## Decision
Use SQLModel (on SQLAlchemy 2.0) with UUIDv4 primary keys, timezone-aware UTC timestamps, composite filter indexes, and Alembic migrations (`0001`→`0005`). SQLite is allowed only in isolated unit/API tests.

## Consequences
- **Positive:** No guessable sequential resource IDs, explicit referential integrity (`409` when deleting services with history), data-preserving `0004` migration, and tested upgrade paths.
- **Negative:** `0004_uuid_data_model` is intentionally irreversible without restoring a pre-migration backup.
