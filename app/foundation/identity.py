"""Verify staff tokens and resolve separately authenticated synthetic PBX lines."""
from dataclasses import dataclass
from hashlib import sha256
from hmac import compare_digest
from ipaddress import ip_address
from typing import Annotated, Literal
from urllib.parse import urlsplit

import httpx
import jwt
from fastapi import Depends, Header, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select

from app.foundation.schema_v1 import lines, users

Role = Literal["hospital-admin", "front-desk"]
bearer = HTTPBearer(auto_error=False)


class LineCredential(BaseModel):
    tenant: str = Field(min_length=1, max_length=80)
    token_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class IdentitySettings(BaseModel):
    issuer: str = "http://127.0.0.1:8081/realms/hospital-demo"
    audience: str = "hospital-api"
    staff_client: str = "hospital-staff"
    jwks_url: str = "http://127.0.0.1:8081/realms/hospital-demo/protocol/openid-connect/certs"
    bridge_lines: dict[str, LineCredential] = Field(default_factory=dict)

    @field_validator("jwks_url", "issuer")
    @classmethod
    def local_identity_url(cls, value):
        url = urlsplit(value)
        try:
            allowed = bool(url.hostname and ip_address(url.hostname).is_loopback)
        except ValueError:
            allowed = url.hostname == "keycloak"
        if (
            not allowed or url.scheme not in {"http", "https"} or not url.path
            or url.username is not None or url.password is not None or url.query or url.fragment
        ):
            raise ValueError("Use a local Keycloak URL")
        return value


@dataclass(frozen=True)
class Access:
    tenant: str
    role: Role | None = None
    user_id: str | None = None
    line_id: str | None = None


def unauthorized():
    return HTTPException(401, "Valid credentials required", headers={"WWW-Authenticate": "Bearer"})


class StaffIdentity:
    def __init__(self, db, settings, *, load_keys=None):
        self.db = db
        self.settings = settings
        self.load_keys = load_keys if load_keys is not None else self.fetch_keys

    def fetch_keys(self):
        with httpx.Client(timeout=3, trust_env=False, follow_redirects=False) as client:
            reply = client.get(self.settings.jwks_url)
            reply.raise_for_status()
            return reply.json()["keys"]

    def __call__(self, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if not credentials or len(credentials.credentials) > 12000:
            raise unauthorized()
        token = credentials.credentials
        try:
            header = jwt.get_unverified_header(token)
            kid = header.get("kid")
            if header.get("alg") != "RS256" or not isinstance(kid, str):
                raise ValueError("unexpected token algorithm or key")
            keys = [
                key for key in self.load_keys()
                if key.get("kid") == kid and key.get("kty") == "RSA"
                and key.get("use", "sig") == "sig" and key.get("alg", "RS256") == "RS256"
            ]
            if len(keys) != 1:
                raise ValueError("unknown or ambiguous signing key")
            claims = jwt.decode(
                token, jwt.PyJWK.from_dict(keys[0], algorithm="RS256").key,
                algorithms=["RS256"], issuer=self.settings.issuer, audience=self.settings.audience,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
            tenant = claims["hospital_id"]
            roles = claims["realm_access"]["roles"]
            if (
                claims.get("typ") != "Bearer" or claims.get("azp") != self.settings.staff_client
                or not isinstance(tenant, str) or not 1 <= len(tenant) <= 80
            ):
                raise ValueError("missing tenant or access token type")
            if not isinstance(roles, list):
                raise ValueError("missing roles")
        except (jwt.PyJWTError, KeyError, TypeError, ValueError, httpx.HTTPError, AttributeError):
            raise unauthorized() from None
        with self.db.transaction(tenant) as connection:
            user = connection.execute(select(users.c.id, users.c.role).where(
                users.c.hospital_id == tenant, users.c.subject == claims["sub"], users.c.active.is_(True),
            )).one_or_none()
        if user is None or user.role not in roles:
            raise HTTPException(403, "Staff membership required")
        return Access(tenant, user.role, user.id)

    def gateway(self, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
                line: Annotated[str | None, Header(alias="X-Trusted-Line")] = None):
        configured = self.settings.bridge_lines.get(line) if line else None
        if (not credentials or not configured or len(credentials.credentials) > 512 or not
            compare_digest(sha256(credentials.credentials.encode()).hexdigest(), configured.token_sha256)):
            raise unauthorized()
        with self.db.transaction(configured.tenant) as connection:
            result = connection.execute(select(lines.c.id).where(
                lines.c.hospital_id == configured.tenant, lines.c.id == line, lines.c.active.is_(True),
            )).scalar_one_or_none()
        if result is None:
            raise HTTPException(404, "Line unavailable")
        return Access(configured.tenant, line_id=result)
