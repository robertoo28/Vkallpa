from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from secrets import token_urlsafe
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlparse
from urllib.request import Request, urlopen

from fastapi import HTTPException, status

from ..core.mongo import get_oauth_states_collection
from ..core.settings import settings
from .service import CurrentUserContext, authenticate_oauth_user


@dataclass(frozen=True)
class OAuthProviderConfig:
    id: str
    label: str
    client_id: str
    client_secret: str
    authorize_url: str
    token_url: str
    userinfo_url: str
    scopes: str


def list_oauth_providers() -> list[OAuthProviderConfig]:
    """Return enabled OAuth providers with complete credentials."""
    providers = [
        OAuthProviderConfig(
            id="google",
            label="Google",
            client_id=settings.oauth_google_client_id or "",
            client_secret=settings.oauth_google_client_secret or "",
            authorize_url=settings.oauth_google_authorize_url,
            token_url=settings.oauth_google_token_url,
            userinfo_url=settings.oauth_google_userinfo_url,
            scopes=settings.oauth_google_scopes,
        ),
        OAuthProviderConfig(
            id="microsoft",
            label="Microsoft",
            client_id=settings.oauth_microsoft_client_id or "",
            client_secret=settings.oauth_microsoft_client_secret or "",
            authorize_url=settings.oauth_microsoft_authorize_url,
            token_url=settings.oauth_microsoft_token_url,
            userinfo_url=settings.oauth_microsoft_userinfo_url,
            scopes=settings.oauth_microsoft_scopes,
        ),
    ]
    return [
        provider
        for provider in providers
        if provider.client_id and provider.client_secret
    ]


def build_oauth_authorization(provider_id: str, redirect_uri: str | None) -> dict:
    """Create a one-use state and provider authorization URL."""
    provider = _get_oauth_provider(provider_id)
    callback_uri = _resolve_redirect_uri(provider.id, redirect_uri)
    state = token_urlsafe(32)
    now = _utcnow()
    get_oauth_states_collection().insert_one(
        {
            "state_hash": _hash_state(state),
            "provider": provider.id,
            "redirect_uri": callback_uri,
            "expires_at": now + timedelta(minutes=settings.oauth_state_expire_minutes),
            "used_at": None,
            "created_at": now,
            "updated_at": now,
        }
    )
    query = urlencode(
        {
            "response_type": "code",
            "client_id": provider.client_id,
            "redirect_uri": callback_uri,
            "scope": provider.scopes,
            "state": state,
            "prompt": "select_account",
        }
    )
    return {
        "provider": provider.id,
        "authorization_url": f"{provider.authorize_url}?{query}",
        "state": state,
    }


def complete_oauth_authorization(
    provider_id: str,
    code: str,
    state: str,
) -> CurrentUserContext:
    """Exchange an OAuth authorization code and return the matched app user."""
    provider = _get_oauth_provider(provider_id)
    state_doc = _consume_oauth_state(provider.id, state)
    token_payload = _exchange_authorization_code(
        provider,
        code,
        state_doc["redirect_uri"],
    )
    access_token = token_payload.get("access_token")
    if not isinstance(access_token, str) or not access_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OAuth authorization failed",
        )
    profile = _fetch_user_profile(provider, access_token)
    email = _extract_profile_email(profile)
    return authenticate_oauth_user(email, provider.id)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _hash_state(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _get_oauth_provider(provider_id: str) -> OAuthProviderConfig:
    for provider in list_oauth_providers():
        if provider.id == provider_id:
            return provider
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="OAuth provider is not configured",
    )


def _origin(value: str) -> str:
    parsed = urlparse(value)
    return f"{parsed.scheme}://{parsed.netloc}"


def _resolve_redirect_uri(provider_id: str, redirect_uri: str | None) -> str:
    callback_uri = (redirect_uri or settings.oauth_redirect_uri).strip()
    parsed_callback = urlparse(callback_uri)
    allowed_origins = {
        _origin(settings.frontend_base_url),
        _origin(settings.oauth_redirect_uri),
    }
    if (
        _origin(callback_uri) not in allowed_origins
        or parsed_callback.path != f"/login/oauth/callback/{provider_id}"
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid OAuth redirect URI",
        )
    return callback_uri


def _consume_oauth_state(provider_id: str, state: str) -> dict[str, Any]:
    states = get_oauth_states_collection()
    state_doc = states.find_one(
        {
            "state_hash": _hash_state(state),
            "provider": provider_id,
            "used_at": None,
        }
    )
    now = _utcnow()
    expires_at = state_doc.get("expires_at") if state_doc else None
    if (
        not state_doc
        or not isinstance(expires_at, datetime)
        or _as_utc(expires_at) < now
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired OAuth state",
        )

    states.update_one(
        {"_id": state_doc["_id"]},
        {"$set": {"used_at": now, "updated_at": now}},
    )
    return state_doc


def _exchange_authorization_code(
    provider: OAuthProviderConfig,
    code: str,
    redirect_uri: str,
) -> dict[str, Any]:
    return _post_form_json(
        provider.token_url,
        {
            "grant_type": "authorization_code",
            "code": code,
            "client_id": provider.client_id,
            "client_secret": provider.client_secret,
            "redirect_uri": redirect_uri,
        },
    )


def _fetch_user_profile(
    provider: OAuthProviderConfig,
    access_token: str,
) -> dict[str, Any]:
    return _get_json(provider.userinfo_url, access_token)


def _post_form_json(url: str, data: dict[str, str]) -> dict[str, Any]:
    encoded = urlencode(data).encode("utf-8")
    request = Request(
        url,
        data=encoded,
        headers={
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
        },
        method="POST",
    )
    return _send_json_request(request)


def _get_json(url: str, access_token: str) -> dict[str, Any]:
    request = Request(
        url,
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {access_token}",
        },
        method="GET",
    )
    return _send_json_request(request)


def _send_json_request(request: Request) -> dict[str, Any]:
    try:
        with urlopen(  # noqa: S310
            request,
            timeout=settings.oauth_http_timeout_seconds,
        ) as response:
            raw_body = response.read().decode("utf-8")
    except HTTPError as exc:
        detail = exc.read().decode("utf-8") if exc.fp else ""
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=detail or "OAuth authorization failed",
        ) from exc
    except URLError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="OAuth provider unavailable",
        ) from exc

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="OAuth provider returned an invalid response",
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="OAuth provider returned an invalid response",
        )
    return payload


def _extract_profile_email(profile: dict[str, Any]) -> str:
    if profile.get("email_verified") is False:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="OAuth email is not verified",
        )

    for key in ("email", "preferred_username", "upn"):
        value = profile.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip().lower()

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="OAuth profile does not include an email",
    )
