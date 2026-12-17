# Runbooks

Short, tested procedures for one host running Docker Compose. Commands are PowerShell from the
repository root; on the server add `-f docker-compose.yml -f docker-compose.prod.yml` to every
`docker compose` command.

- [Deploy and roll back the application](deploy.md)
- [Refresh the corpus and roll back a corpus release](corpus.md)
- [Back up and restore](backup-restore.md)
- [Investigate a bad answer or a failed request](incident.md)
- [Docker Desktop stops answering](docker-desktop-hang.md) (local development on Windows)
