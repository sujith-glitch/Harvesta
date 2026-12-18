"""
FastAPI Router for Google OAuth 2.0 "Continue with Google" authentication.

Endpoints (mounted under /api/auth):
  GET /api/auth/google/status    -> whether Google login is configured
  GET /api/auth/google/login     -> 302 redirect to Google consent screen
  GET /api/auth/google/callback  -> exchanges the code, creates/links the
                                    farmer account, issues the platform JWT,
                                    then redirects the browser to the frontend
                                    callback page (/auth/google/callback?token=...)
"""

import logging
import os
import secrets
import urllib.parse
import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import User
from backend.app.services.auth_service import AuthService
from backend.app.services.google_service import GoogleService, GoogleServiceError
from backend.app.services.analytics_service import AnalyticsService
from backend.app.routes.auth import parse_client_device_and_platform

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/auth", tags=["Google OAuth"])


def _safe_frontend_callback(state_value: Optional[str], request: Request) -> str:
    """
    Resolves and validates the frontend page the browser should land on after
    Google auth. Accepts the value passed through the OAuth `state` parameter,
    defaulting to FRONTEND_URL / localhost. Only http(s) URLs are allowed.
    """
    frontend_url = (
        state_value
        or os.getenv("FRONTEND_URL", "").strip()
        or "http://localhost:5173"
    ).strip()

    if not frontend_url.startswith(("http://", "https://")):
        frontend_url = "http://localhost:5173"
    return frontend_url.rstrip("/")


@router.get(
    "/google/status",
    summary="Check whether Google login is configured on this server"
)
def google_status():
    return {
        "configured": GoogleService.is_configured(),
        "auth_url": "/api/auth/google/login" if GoogleService.is_configured() else None
    }


@router.get(
    "/google/login",
    summary="Start Google OAuth 2.0 login (redirects to Google consent screen)"
)
def google_login(
    request: Request,
    redirect_uri: str = Query(
        ...,
        description="Frontend callback page URL, e.g. https://harvesta-alpha.vercel.app/auth/google/callback"
    ),
):
    if not GoogleService.is_configured():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Google login is not configured on this server. "
                "Set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET environment variables."
            ),
        )

    # The redirect_uri Google must return the browser to lives on THIS backend.
    backend_callback = GoogleService.get_redirect_uri(str(request.base_url))

    # Carry the frontend callback page through the OAuth `state` parameter.
    state = _safe_frontend_callback(redirect_uri, request)

    auth_url = GoogleService.build_auth_url(backend_callback, state)
    return RedirectResponse(url=auth_url, status_code=status.HTTP_302_FOUND)


@router.get(
    "/google/callback",
    summary="Google OAuth 2.0 callback — exchanges code, logs the farmer in"
)
def google_callback(
    request: Request,
    code: Optional[str] = Query(None),
    state: Optional[str] = Query(None),
    error: Optional[str] = Query(None),
    error_description: Optional[str] = Query(None),
    db: Session = Depends(get_db),
):
    frontend_callback = _safe_frontend_callback(state, request)

    def fail(reason: str) -> RedirectResponse:
        params = urllib.parse.urlencode({"error": reason})
        return RedirectResponse(
            url=f"{frontend_callback}/auth/google/callback?{params}",
            status_code=status.HTTP_302_FOUND,
        )

    if error:
        return fail(error_description or error)

    if not code:
        return fail("Google did not return an authorization code.")

    # The redirect_uri must byte-match the one used to start the flow.
    backend_callback = GoogleService.get_redirect_uri(str(request.base_url))

    try:
        tokens = GoogleService.exchange_code(code, backend_callback)
        profile = GoogleService.get_user_info(tokens.get("access_token", ""))
    except (GoogleServiceError, Exception) as e:
        logger.error(f"Google OAuth callback failed: {e}")
        return fail("Google sign-in failed. Please try again.")

    google_sub = str(profile.get("id") or profile.get("sub") or "").strip()
    google_email = str(profile.get("email") or "").strip().lower()
    google_name = str(profile.get("name") or "").strip()

    if not google_sub or not google_email:
        return fail("Google profile did not include an email address.")

    # 1) Existing account already linked to this Google identity
    user = db.query(User).filter(User.google_sub == google_sub).first()

    # 2) Existing email account with the same verified Google email -> link it
    if not user:
        user = db.query(User).filter(User.email == google_email).first()
        if user:
            user.google_sub = google_sub
            user.auth_provider = "google"
            # Google has already verified this address
            user.is_verified = True
            # Registration is complete once a Google identity is attached;
            # clear any pending two-device signup handshake.
            user.verification_token_hash = None
            user.verification_token_expires_at = None

    # 3) Brand new farmer account with an unusable random password
    if not user:
        user = User(
            email=google_email,
            full_name=google_name or google_email.split("@")[0].title(),
            hashed_password=AuthService.hash_password(secrets.token_urlsafe(32)),
            is_verified=True,
            role="farmer",
            google_sub=google_sub,
            auth_provider="google",
            created_at=datetime.utcnow(),
        )
        db.add(user)

    db.commit()
    db.refresh(user)

    # Issue the platform JWT and hand it to the frontend callback page
    token = AuthService.create_access_token(user.id, user.email)

    # Session & activity telemetry (never blocks login when analytics fails)
    session_id = f"sess_{uuid.uuid4().hex}"
    try:
        user_agent = request.headers.get("user-agent", "")
        client_ip = request.headers.get("x-forwarded-for", request.client.host if request.client else None)
        if client_ip and "," in client_ip:
            client_ip = client_ip.split(",")[0].strip()
        device_type, platform = parse_client_device_and_platform(user_agent)
        AnalyticsService.create_session(
            db=db,
            user_id=user.id,
            session_id=session_id,
            device_type=device_type,
            platform=platform,
            user_agent=user_agent,
            ip_address=client_ip,
        )
        AnalyticsService.log_activity_event(
            db=db,
            event_name="login_success",
            user_id=user.id,
            session_id=session_id,
            feature="auth",
            metadata={"device_type": device_type, "platform": platform, "provider": "google"},
        )
    except Exception as e:
        logger.warning(f"Google login telemetry skipped: {e}")
        session_id = ""

    params = urllib.parse.urlencode({
        "token": token,
        "email": user.email,
        "name": user.full_name,
        "session_id": session_id or "",
    })
    return RedirectResponse(
        url=f"{frontend_callback}/auth/google/callback?{params}",
        status_code=status.HTTP_302_FOUND,
    )
