"""Who is calling (ADR-016). The API's only source of identity and role: never the request body,
never the prompt.

- `dev`: X-User-Id / X-User-Role headers, for local development and tests only.
- `oidc`: an OpenID Connect access token (`Authorization: Bearer ...`) signed by the identity
  provider; the user is its `sub`, the role comes from a claim mapped to our roles.
"""

from collections.abc import Callable, Mapping
from typing import Any, Protocol

import jwt

from knowledge_platform.config import Settings
from knowledge_platform.contracts import Identity, Role

RANK = {Role.USER: 0, Role.CURATOR: 1, Role.ADMIN: 2}


class AuthError(Exception):
    """No identity, or one that cannot be trusted."""


class Authenticator(Protocol):
    def identify(self, headers: Mapping[str, str]) -> Identity: ...


class DevAuthenticator:
    """Trusts the caller's headers. Never use outside development."""

    def identify(self, headers: Mapping[str, str]) -> Identity:
        user_id = headers.get("x-user-id")
        if not user_id:
            raise AuthError("missing X-User-Id header")
        try:
            return Identity(user_id=user_id, role=Role(headers.get("x-user-role") or Role.USER))
        except ValueError:
            raise AuthError("invalid identity headers") from None


class OidcAuthenticator:
    """Verifies the signature, issuer, audience and expiry of a bearer token."""

    ALGORITHMS = ("RS256", "ES256")

    def __init__(
        self,
        *,
        issuer: str,
        audience: str,
        role_claim: str,
        role_map: Mapping[str, Role],
        signing_key: Callable[[str], Any],
    ) -> None:
        self.issuer = issuer
        self.audience = audience
        self.role_claim = role_claim
        self.role_map = role_map
        self.signing_key = signing_key  # token -> public key (from the provider's JWKS)

    def identify(self, headers: Mapping[str, str]) -> Identity:
        scheme, _, token = headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not token:
            raise AuthError("missing bearer token")
        try:
            claims = jwt.decode(
                token,
                self.signing_key(token),
                algorithms=list(self.ALGORITHMS),
                audience=self.audience,
                issuer=self.issuer,
                options={"require": ["exp", "iat", "sub"]},
            )
        except (jwt.PyJWTError, ValueError) as exc:
            raise AuthError(f"invalid token: {exc}") from None
        return Identity(user_id=str(claims["sub"])[:128], role=self._role(claims))

    def _role(self, claims: Mapping[str, Any]) -> Role:
        """The highest of our roles that the token's role claim maps to; USER otherwise."""
        value = claims.get(self.role_claim) or []
        names = [value] if isinstance(value, str) else list(value)
        roles = [self.role_map[n] for n in names if n in self.role_map]
        return max(roles, key=RANK.__getitem__, default=Role.USER)


def authenticator_from(settings: Settings) -> Authenticator:
    if settings.auth_mode == "dev":
        return DevAuthenticator()
    if not (settings.oidc_issuer and settings.oidc_audience and settings.oidc_jwks_url):
        raise ValueError(
            "KP_AUTH_MODE=oidc needs KP_OIDC_ISSUER, KP_OIDC_AUDIENCE, KP_OIDC_JWKS_URL"
        )
    jwks = jwt.PyJWKClient(settings.oidc_jwks_url, cache_keys=True, lifespan=3600)
    return OidcAuthenticator(
        issuer=settings.oidc_issuer,
        audience=settings.oidc_audience,
        role_claim=settings.oidc_role_claim,
        role_map=settings.oidc_role_map,
        signing_key=lambda token: jwks.get_signing_key_from_jwt(token).key,
    )
