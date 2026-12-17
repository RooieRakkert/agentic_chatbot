"""Concurrent chat load test (P6.E.1) against a running API.

    uv run python tests/load/chat_load.py --users 8 --questions 2

Each simulated user asks its questions one after another; users run in parallel. Reports the
status codes and latency percentiles. Overload must show up as 429/503, never as 500s or
hangs. Uses dev-mode identity headers, so run it against a local stack.
"""

import argparse
import statistics
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import httpx

DOMAIN = "cao_ziekenhuizen"  # questions below are for this pack
QUESTIONS = [
    "Hoeveel bedraagt de eindejaarsuitkering?",
    "Hoeveel roostervrije weekends heb ik recht op?",
    "Mag ik een bijbaan hebben?",
    "Wat staat er in artikel 6.14?",
]


def user(api: str, number: int, questions: int) -> list[tuple[int, float]]:
    results = []
    with httpx.Client(timeout=300) as client:
        for i in range(questions):
            started = time.perf_counter()
            response = client.post(
                f"{api}/api/v1/chat",
                json={
                    "domain_id": DOMAIN,
                    "message": QUESTIONS[(number + i) % len(QUESTIONS)],
                },
                headers={"X-User-Id": f"load-{number}"},
            )
            results.append((response.status_code, time.perf_counter() - started))
    return results


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--users", type=int, default=8)
    parser.add_argument("--questions", type=int, default=2)
    args = parser.parse_args()
    started = time.perf_counter()
    with ThreadPoolExecutor(args.users) as pool:
        runs = pool.map(lambda n: user(args.api, n, args.questions), range(args.users))
        results = [r for run in runs for r in run]
    codes = Counter(code for code, _ in results)
    ok = sorted(seconds for code, seconds in results if code == 200)
    print(f"{len(results)} requests in {time.perf_counter() - started:.0f} s: {dict(codes)}")
    if ok:
        p95 = ok[min(len(ok) - 1, int(len(ok) * 0.95))]
        print(f"answered: p50 {statistics.median(ok):.1f} s, p95 {p95:.1f} s, max {ok[-1]:.1f} s")


if __name__ == "__main__":
    main()
