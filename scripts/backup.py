"""Back up the database and the source blobs, and prove the backup restores (P6.D.6).

    uv run python scripts/backup.py              # backup into backups/<timestamp>/
    uv run python scripts/backup.py --verify     # also restore it into a scratch database
                                                 # and compare row counts with the live one

Runs against the Docker Compose stack (`postgres` and `api` services). The scratch database
(kp_restore_check) is dropped afterwards; the live database is never touched.
"""

import argparse
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

DB = "knowledge_platform"
SCRATCH = "kp_restore_check"
TABLES = [
    "domains",
    "documents",
    "document_versions",
    "sections",
    "chunks",
    "chunk_embeddings",
    "conversations",
    "messages",
    "feedback",
    "review_requests",
    "corpus_releases",
]


def compose(*args: str, stdout: object = None, input_file: Path | None = None) -> str:
    command = ["docker", "compose", *args]
    if input_file is not None:
        with input_file.open("rb") as handle:
            result = subprocess.run(command, stdin=handle, capture_output=True, check=True)
    elif stdout is not None:
        result = subprocess.run(command, stdout=stdout, stderr=subprocess.PIPE, check=True)
    else:
        result = subprocess.run(command, capture_output=True, check=True)
    return (result.stdout or b"").decode() if stdout is None else ""


def psql(database: str, sql: str) -> str:
    return compose("exec", "-T", "postgres", "psql", "-U", "kp", "-d", database, "-tAc", sql)


def counts(database: str) -> dict[str, int]:
    return {t: int(psql(database, f"SELECT count(*) FROM {t}").strip()) for t in TABLES}


def backup(target: Path) -> Path:
    target.mkdir(parents=True)
    dump = target / "db.dump"
    with dump.open("wb") as out:
        compose("exec", "-T", "postgres", "pg_dump", "-U", "kp", "-Fc", DB, stdout=out)
    try:
        compose("cp", "api:/app/data/blobs", str(target / "blobs"))
    except subprocess.CalledProcessError:
        # Sources ingested from the host keep their blobs in ./data/blobs; they are
        # content-addressed copies of public downloads and can be fetched again.
        print("  no blobs in the api container (ingested from the host?): database only")
    return dump


def verify(dump: Path) -> bool:
    psql("postgres", f"DROP DATABASE IF EXISTS {SCRATCH}")
    psql("postgres", f"CREATE DATABASE {SCRATCH}")
    try:
        compose(
            "exec",
            "-T",
            "postgres",
            "pg_restore",
            "-U",
            "kp",
            "-d",
            SCRATCH,
            "--no-owner",
            input_file=dump,
        )
        live, restored = counts(DB), counts(SCRATCH)
    finally:
        psql("postgres", f"DROP DATABASE IF EXISTS {SCRATCH}")
    for table in TABLES:
        mark = "ok" if live[table] == restored[table] else "DIFFERENT"
        print(f"  {table:<18} live {live[table]:>7}  restored {restored[table]:>7}  {mark}")
    return live == restored


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dir", type=Path, default=Path("backups"))
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    target = args.dir / datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    dump = backup(target)
    blobs = sum(1 for p in (target / "blobs").rglob("*") if p.is_file())  # 0 if none
    print(f"BACKED UP  {dump} ({dump.stat().st_size // 1024} KiB) and {blobs} blob(s)")
    if args.verify:
        ok = verify(dump)
        print("RESTORE CHECK  " + ("passed" if ok else "FAILED: counts differ"))
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
