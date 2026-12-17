# Back up and restore

## Back up
`uv run python scripts/backup.py --verify`

Writes `backups/<timestamp>/db.dump` (pg_dump custom format) and the source blobs from the API
container, then restores the dump into a scratch database `kp_restore_check` and compares the
row counts of every table with the live database. Copy `backups/` off the host. Schedule it
daily (Windows Task Scheduler or cron).

Restore check of 2026-12-17: 11 tables, identical counts (1,094 chunks, 883 embeddings,
32 conversations), 3.5 MB dump.

The model weights (`data/models/llm`) and the embedding model cache are downloads and need no
backup: `kp download-llm` fetches them again.

## Restore (replaces the live database)
1. Stop the writers: `docker compose stop api frontend`.
2. `docker compose exec -T postgres dropdb -U kp knowledge_platform`
3. `docker compose exec -T postgres createdb -U kp knowledge_platform`
4. `Get-Content -AsByteStream backups\<ts>\db.dump | docker compose exec -T postgres pg_restore -U kp -d knowledge_platform --no-owner`
   (PowerShell 7; in Git Bash: `docker compose exec -T postgres pg_restore -U kp -d knowledge_platform --no-owner < backups/<ts>/db.dump`)
5. `docker compose up -d --wait`, then the smoke test from [deploy](deploy.md).
