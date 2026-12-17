# Threat model

Scope: one host running the stack from `docker-compose.yml` + `docker-compose.prod.yml`;
employees ask questions about public collective agreements; HR staff (curators) see the
evidence and the hand-off queue. The documents are public; conversations are personal data.

## Assets
| Asset | Why it matters |
|---|---|
| Conversations, hand-off requests | Personal data (health, family, pay situations) |
| Answers | Employees act on them; a wrong rule costs money or rights |
| Corpus and releases | Decide what the assistant may say |
| Credentials (DB password, OIDC settings) | Access to all of the above |

## Threats and controls
| Threat | Control | Tested by |
|---|---|---|
| Calling the API as someone else | OIDC token verification (signature, issuer, audience, expiry); dev headers ignored in oidc mode | `tests/integration/test_security.py` (8 bypass cases) |
| Role escalation | Role only from the token claim via an explicit map; admin routes check the role | `test_role_comes_from_the_token_only` |
| Reading another user's conversation | Ownership check; 404 without revealing existence | `test_valid_token_is_the_identity` |
| Prompt injection by the user | Agent prompt treats the message as data; answer prompt treats evidence as quoted text; citations validated against retrieved evidence; numbers checked | `test_injected_instructions_stay_data`, adversarial eval split |
| Prompt injection via documents | Only pinned, checksummed sources from the domain pack are ingested; evidence is quoted, never executed; the agent has no tool that writes, fetches URLs or runs code | ingestion checksum tests, tool allowlist tests |
| The model calling unapproved tools | No free tool calling: the graph picks tools; `ToolBox` enforces the domain allowlist and role on every call | `tests/unit/agent/test_tools_and_checks.py` |
| Invented answers | Evidence threshold, citation validation, number check, abstention | evaluation runs (unsupported-claim rate) |
| Denial of service, cost | Per-user rate limit, request size limits, bounded concurrency with 503, agent deadline | `test_rate_limit_per_user`, `test_overload_is_a_controlled_503`, load test |
| Data services exposed | Only the TLS proxy is published in production; locally ports bind to 127.0.0.1; `/metrics` and API docs not proxied | `docker compose config`, Caddyfile |
| Personal data in logs | Message text never logged; JSON logs pass a redaction filter (e-mail, phone, 9-digit numbers, bearer tokens) | `tests/unit/observability/test_logging.py` |
| Keeping personal data too long | `kp purge` with `KP_RETENTION_DAYS` (default 90) | `test_purge_deletes_only_old_conversations` |
| Losing data | `scripts/backup.py --verify` restores into a scratch database and compares row counts | runbook, last run 2026-12-17 |
| A bad corpus going live | Corpus releases; rollback re-publishes the previous release | `tests/integration/test_releases.py` |

## Residual risks
- The sign-in proxy for the chat UI is not yet chosen (depends on the identity provider).
- Rate limits are per process and reset on restart.
- The local LLM runs with full GPU access in its container; it has no network egress need,
  which a firewall rule on the host should enforce.
- Hand-off requests contain the user's questions verbatim; curators must treat them as
  personal data.
