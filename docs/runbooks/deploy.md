# Deploy and roll back the application

## Deploy

`scripts/release.py` runs steps 2-5 and the corpus promotion in one go and stops at the first
failure (`--dry-run` shows the commands). By hand:

1. `git pull` the release tag.
2. Back up first: `uv run python scripts/backup.py --verify` (see [backup-restore](backup-restore.md)).
3. `docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build --wait`.
   The API container runs `alembic upgrade head` before it starts.
4. Smoke test: `curl.exe -s https://<site>/health/ready` shows `"status":"ok"`; ask one
   question in the UI and check that it cites a source.
5. Run the locked evaluation if prompts, retrieval or the model changed:
   `docker compose exec api kp eval --domain cao_ziekenhuizen --split test --mode agent --judge`,
   and compare it with the previous report (`kp eval-compare`). Do not promote a release whose
   behaviour or citation scores drop.

## Roll back
1. `git checkout <previous tag>` and repeat step 3.
2. Migrations only add tables or columns, so the old code runs on the new schema. If a
   migration must be undone: `docker compose exec api alembic downgrade -1` (take a backup first).
