"""API-key authentication for edge nodes and dashboard clients.

Behaviour:
- If the ``API_TOKEN`` environment variable is set, every ``/api/*`` route
  (except ``/api/health``), the ``/uploads`` static mount and the dashboard
  WebSocket require the key, supplied either via the ``X-API-Key`` header or
  an ``api_key`` query parameter (the query form exists because browsers
  cannot set custom headers on ``<img>``/``WebSocket`` requests).
- If ``API_TOKEN`` is empty/unset the server runs in open dev mode and a
  warning is logged once at startup.
"""

import logging
import os
import secrets

from fastapi import HTTPException, Request, WebSocket, status

logger = logging.getLogger("backend.auth")


def get_api_token() -> str:
    return os.getenv("API_TOKEN", "").strip()


def auth_enabled() -> bool:
    return bool(get_api_token())


def _key_from_request(request: Request) -> str:
    header_key = request.headers.get("x-api-key", "")
    if header_key:
        return header_key
    return request.query_params.get("api_key", "")


def is_authorized(key: str) -> bool:
    token = get_api_token()
    if not token:
        return True
    return secrets.compare_digest(key, token)


def check_request(request: Request) -> bool:
    return is_authorized(_key_from_request(request))


async def require_api_key(request: Request) -> None:
    """FastAPI dependency guarding protected routes."""
    if not check_request(request):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API key",
        )


async def authorize_websocket(websocket: WebSocket) -> bool:
    """Authorize a dashboard WebSocket via ``?api_key=`` query parameter.

    Accepts the connection when authorized; otherwise accepts-then-closes
    with policy-violation code 4401 so the client sees a clean reason.
    """
    key = websocket.query_params.get("api_key", "")
    if is_authorized(key):
        return True
    await websocket.close(code=4401)
    return False


def log_startup_mode() -> None:
    if auth_enabled():
        logger.info("API-key authentication is ENABLED (X-API-Key / ?api_key=).")
    else:
        logger.warning(
            "API_TOKEN is not set - running in OPEN DEV MODE. "
            "Set the API_TOKEN environment variable to enforce authentication."
        )