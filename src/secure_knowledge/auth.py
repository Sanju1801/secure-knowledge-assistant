import hashlib
import hmac
from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from secure_knowledge.config import get_settings
from secure_knowledge.models import Identity

# auto_error=False so a missing header goes through our own audit-logged 401 path.
# Registering this scheme makes Swagger UI show the Authorize button.
bearer_scheme = HTTPBearer(auto_error=False, description="Employee API key")


def resolve_api_key(api_key: str, key_map: dict[str, str] | None = None) -> Identity | None:
    """Resolve an opaque key without retaining or logging it."""
    if not api_key:
        return None
    digest = hashlib.sha256(api_key.encode("utf-8")).hexdigest()
    for expected_digest, team in (key_map or get_settings().api_key_hashes_json).items():
        if hmac.compare_digest(digest, expected_digest):
            return Identity(team=team)
    return None


def authenticate(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> Identity:
    token = credentials.credentials if credentials else ""
    identity = resolve_api_key(token)
    if identity is None:
        _log_rejected_call()
        raise _unauthorized()
    return identity


def _log_rejected_call() -> None:
    from secure_knowledge.service import get_service

    get_service().audit.log("unknown", "ask", "", "unauthorized")


def _unauthorized() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
