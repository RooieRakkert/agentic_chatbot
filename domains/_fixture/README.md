# Domain pack: `_fixture` (tests only)

A tiny synthetic domain that every pipeline runs in the test suite (PLAN rule R5).
It differs from the real domain on purpose: English, two levels named `part`/`rule`,
alphanumeric labels (`A1`), a table, a cross-reference (B1 -> B2), and two versions
of the same document with different validity periods (the 2025 one is open-ended).

Change it only together with the tests that depend on it.
