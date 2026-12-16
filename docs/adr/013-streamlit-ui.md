# ADR-013: Streamlit for the first chat UI

**Status:** Accepted (Phase 2)

## Context
The walking skeleton needs a chat screen with a domain selector, citation cards and feedback
buttons. The audience for now is the team and curators, not the public.

## Decision
A single-file **Streamlit** app (`frontend/app.py`) that talks only to the HTTP API
(`KP_API_URL`). It imports nothing from `knowledge_platform`, so it can be replaced by a
proper web front end without touching the back end.

## Consequences
- Fast to build and change; Python only.
- Limited control over layout and no streaming of answers yet. Fine for internal use.
- Identity is a development header (`X-User-Id`, from `KP_UI_USER_ID`) until real sign-in
  arrives in Phase 6.
