"""HTTP client for the API, shared by the chat page and the admin page."""

import os
from typing import Any

import httpx
import streamlit as st

API_URL = os.environ.get("KP_API_URL", "http://localhost:8000")
# Identity used only when the API runs in dev auth mode (ADR-016).
USER_ID = os.environ.get("KP_UI_USER_ID", "dev-user")


def headers() -> dict[str, str]:
    """Behind the sign-in proxy (ADR-016) pass the user's access token on; in development
    send the development identity, which an API in oidc mode ignores."""
    token = st.context.headers.get("X-Forwarded-Access-Token")
    if token:
        return {"Authorization": f"Bearer {token}"}
    return {"X-User-Id": USER_ID, "X-User-Role": st.session_state.get("role", "user")}


def api(method: str, path: str, **kwargs: Any) -> Any:
    response = httpx.request(method, API_URL + path, headers=headers(), timeout=180, **kwargs)
    if response.is_error:
        try:
            error = response.json()["error"]
        except (ValueError, KeyError):
            error = {"code": "http_error", "message": response.text, "request_id": "?"}
        raise RuntimeError(
            f"{error['message']} (code {error['code']}, request {error['request_id']})"
        )
    return response.json() if response.content else None
