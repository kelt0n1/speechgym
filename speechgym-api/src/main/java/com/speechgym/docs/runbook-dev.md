# Dev Runbook

See [RUNNING.txt](../../../../../../../RUNNING.txt) in the repository root for the current launch instructions, model profiles and data migration notes.

Run commands from the speechgym directory.

## Core Stack

```powershell
docker compose build speechgym-api
docker compose up -d postgres rabbitmq speechgym-api
```

Only PostgreSQL, RabbitMQ and the API are enabled by default. Files are stored
as BYTEA in PostgreSQL, using Flyway migration V7. MinIO is no longer required.

The API accepts registrations, sessions, uploads and queued analysis jobs.
Rabbit listeners default to disabled so pending work waits for the models.

## Analysis Services

```powershell
docker compose up -d --build asr-service
docker compose up -d --build speechgym-report-service
docker compose up -d --build voice-analyzer
```

After their health endpoints are ready, enable the API worker:

```powershell
$env:ANALYSIS_WORKERS_ENABLED = "true"
docker compose up -d --no-deps --force-recreate speechgym-api
```

Profiles: asr, nlp, voice, or models for all three. The services share the
Compose network; adding them later does not change API service URLs.

## Checks Without Docker

```powershell
cd speechgym-api
.\mvnw.cmd clean test -B -ntp
.\mvnw.cmd package -DskipTests -B -ntp
```

Tests use H2 and JPA storage; no models are loaded. Validate native PostgreSQL
migrations and image startup in the subsequent Docker verification.

## Data

V7 creates storage_objects without modifying previous migrations or metadata.
Old MinIO file contents require a separate transfer preserving bucket/key.
Keep the old MinIO volume until that transfer is complete. PostgreSQL backups
now include file bytes. Never use down -v for routine shutdown.
