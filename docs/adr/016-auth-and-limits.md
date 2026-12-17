# ADR-016: OIDC bearer tokens, in-process limits

**Status:** Accepted (Phase 6)

## Context
Until Phase 5 the API trusted `X-User-Id` / `X-User-Role` headers. A hospital already has an
identity provider (typically Microsoft Entra ID) that speaks OpenID Connect; employees should
not get another password. The deployment is one host with one API process (ADR-010).

## Decision
- **`KP_AUTH_MODE=oidc`**: the API accepts only `Authorization: Bearer <access token>`, verified
  with the provider's published keys (JWKS, cached for an hour): signature (RS256/ES256),
  issuer, audience, expiry, and `sub` must be present. The user is `sub`; the role is the highest
  of our roles that the token's role claim (`KP_OIDC_ROLE_CLAIM`, default `roles`) maps to via
  `KP_OIDC_ROLE_MAP` (e.g. `{"hr": "curator", "admin": "admin"}`); anything else is `user`.
- **`KP_AUTH_MODE=dev`** keeps the header identity for local development and tests. The
  production overlay (`docker-compose.prod.yml`) sets `oidc`.
- Identity is resolved in one place (`api/auth.py`), never from the body or the prompt. Admin
  routes live under `/api/v1/admin/` and check the role on every route (curator: review
  queue; admin: ingestion runs).
- **Chat UI:** behind a sign-in proxy (oauth2-proxy or the hospital's gateway) that forwards
  the user's access token in `X-Forwarded-Access-Token`; the UI passes it on as the bearer
  token. Which proxy depends on the identity provider, so it is not part of this repository yet.
- **Limits in the process, no Redis:** per-user sliding-window rate limit on chat
  (`KP_RATE_LIMIT_PER_MINUTE`, 429), request body limit (`KP_MAX_REQUEST_BYTES`, 413, plus
  1 MB at the proxy), and a semaphore of `KP_MAX_CONCURRENT_CHATS` turns; others wait up to
  `KP_CHAT_QUEUE_SECONDS`, then get 503. With one API process these are exact; Redis becomes
  necessary only with several API replicas.

## Consequences
- Tokens are verified offline; revocation takes effect when the token expires (minutes).
- A UI deployment needs a sign-in proxy configured for the chosen identity provider.
- Limits reset when the API restarts, which is acceptable for abuse protection.
