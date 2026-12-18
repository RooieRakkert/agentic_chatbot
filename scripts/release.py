"""Release pipeline (P6.A.3): back up -> deploy -> smoke test -> locked eval + gates -> promote.

    uv run python scripts/release.py --label 2026-12-18              # local stack
    uv run python scripts/release.py --label 2026-12-18 --prod --build
    uv run python scripts/release.py --label x --dry-run             # print the steps only
    uv run python scripts/release.py --label x --kp-on-host --observability   # Docker Desktop

With KP_AUTH_MODE=oidc (production) the smoke test needs a service account's access token in
KP_SMOKE_TOKEN and --api pointing at the site; locally the dev header identity is used.

Stops at the first failing step; nothing is promoted unless every domain passes its release
gates (`domains/<id>/evals/gates.yaml`). Promotion drafts and publishes a corpus release per
domain (`kp release`), so `kp release rollback` undoes it. The application itself is rolled
back with git and step 2 (docs/runbooks/deploy.md).
"""

import argparse
import json
import os
import shlex
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRANSIENT = 3  # smoke-test retries while the model warms up


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--label", required=True, help="Corpus release label, e.g. a date.")
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--prod", action="store_true", help="Add docker-compose.prod.yml.")
    parser.add_argument("--build", action="store_true", help="Rebuild images before deploying.")
    parser.add_argument(
        "--observability", action="store_true", help="Add docker-compose.observability.yml."
    )
    parser.add_argument(
        "--kp-on-host",
        action="store_true",
        help="Run evals and promotion with the checked-out code on the host (same database and "
        "model, via localhost) instead of `docker compose exec`, which Docker Desktop can drop "
        "on long runs. The checkout must be the deployed commit.",
    )
    parser.add_argument("--skip-backup", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    files = ["-f", "docker-compose.yml"]
    files += ["-f", "docker-compose.prod.yml"] if args.prod else []
    files += ["-f", "docker-compose.observability.yml"] if args.observability else []
    compose = ["docker", "compose", *files]
    kp = (
        ["uv", "run", "--no-sync", "kp"]
        if args.kp_on_host
        else [*compose, "exec", "-T", "api", "kp"]
    )
    domains = served_domains()

    steps: list[tuple[str, list[str] | None]] = []
    if not args.skip_backup:
        steps.append(
            ("Back up and verify", ["uv", "run", "python", "scripts/backup.py", "--verify"])
        )
    steps.append(
        (
            "Deploy (migrations run on start)",
            [*compose, "up", "-d", "--wait"] + ([] if args.build else ["--no-build"]),
        )
    )
    steps.append(("Smoke test", None))
    for domain in domains:
        steps.append(
            (
                f"Locked eval + gates: {domain}",
                [
                    *kp,
                    "eval",
                    "--domain",
                    domain,
                    "--split",
                    "test",
                    "--mode",
                    "agent",
                    "--judge",
                    "--gate",
                ],
            )
        )
    for domain in domains:
        notes = "scripts/release.py, gates passed on the locked test split"
        steps.append(
            (
                f"Promote: {domain}",
                [
                    *kp,
                    "release",
                    "create",
                    "--domain",
                    domain,
                    "--label",
                    args.label,
                    "--notes",
                    notes,
                ],
            )
        )
        steps.append(
            (
                f"Publish: {domain}",
                [*kp, "release", "publish", "--domain", domain, "--label", args.label],
            )
        )

    for number, (title, command) in enumerate(steps, start=1):
        shown = "smoke test against " + args.api if command is None else shlex.join(command)
        print(f"[{number}/{len(steps)}] {title}: {shown}", flush=True)
        if args.dry_run:
            continue
        ok = smoke_test(args.api, domains) if command is None else run(command)
        if not ok:
            sys.exit(f"RELEASE STOPPED at step {number} ({title}); nothing after it ran.")
    print("RELEASED" if not args.dry_run else "DRY RUN: nothing was changed")


def served_domains() -> list[str]:
    """Domain packs the API serves (test-only packs excluded)."""
    import yaml

    found = []
    for pack in sorted((ROOT / "domains").glob("*/domain.yaml")):
        config = yaml.safe_load(pack.read_text(encoding="utf-8"))
        if not config.get("test_only"):
            found.append(config["id"])
    return found


def run(command: list[str]) -> bool:
    return subprocess.run(command, cwd=ROOT).returncode == 0


def smoke_test(api: str, domains: list[str]) -> bool:
    """Ready check, then one answerable dev question per domain must come back cited."""
    if request(f"{api}/health/ready").get("status") != "ok":
        print("  not ready")
        return False
    for domain in domains:
        question = smoke_question(domain)
        for attempt in range(1, TRANSIENT + 1):
            reply = request(f"{api}/api/v1/chat", {"domain_id": domain, "message": question})
            if reply.get("status") == "answered" and reply.get("citations"):
                print(f"  {domain}: answered with {len(reply['citations'])} citation(s)")
                break
            print(f"  {domain}: attempt {attempt} got {reply.get('status') or reply}")
            time.sleep(10)
        else:
            return False
    return True


def smoke_question(domain: str) -> str:
    for line in (ROOT / "domains" / domain / "evals" / "dev.jsonl").read_text("utf-8").splitlines():
        case = json.loads(line)
        if case["expected_behavior"] == "answer" and case["category"] == "direct_fact":
            return str(case["question"])
    raise SystemExit(f"{domain}: no direct_fact question in evals/dev.jsonl for the smoke test")


def request(url: str, body: dict[str, str] | None = None) -> dict:  # type: ignore[type-arg]
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json", "X-User-Id": "release-smoke-test"}
    if token := os.environ.get("KP_SMOKE_TOKEN"):
        headers["Authorization"] = f"Bearer {token}"
    try:
        with urllib.request.urlopen(
            urllib.request.Request(url, data=data, headers=headers), timeout=300
        ) as response:
            return json.loads(response.read())  # type: ignore[no-any-return]
    except OSError as exc:
        return {"error": str(exc)}


if __name__ == "__main__":
    main()
