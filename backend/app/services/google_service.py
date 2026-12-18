"""
Google OAuth 2.0 Service for "Continue with Google" authentication.

Implements the standard web-server flow:
  1) build_auth_url()   -> Google consent screen URL
  2) exchange_code()    -> authorization code for access token
  3) get_user_info()    -> verified Google profile (email, name, sub)

Configuration via environment variables:
  GOOGLE_CLIENT_ID      -> OAuth 2.0 Client ID from Google Cloud Console
  GOOGLE_CLIENT_SECRET  -> OAuth 2.0 Client Secret from Google Cloud Console
  GOOGLE_REDIRECT_URI   -> (optional) exact callback URL; defaults to the
                           request's own base URL + /api/auth/google/callback

Uses urllib (stdlib) so no extra Python packages are required.
"""

import json
import logging
import os
import urllib.parse
import urllib.request
from typing import Dict, Optional

logger = logging.getLogger(__name__)

# Load .env the same way other services do
try:
    from dotenv import load_dotenv
    backend_env = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
    root_env = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", ".env"))
    if os.path.exists(backend_env):
        load_dotenv(backend_env)
    if os.path.exists(root_env):
        load_dotenv(root_env)
except ImportError:
    pass


class GoogleServiceError(Exception):
    """Raised when Google OAuth configuration is missing or a request fails."""


class GoogleService:
    AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
    TOKEN_URL = "https://oauth2.googleapis.com/token"
    USERINFO_URL = "https://www.googleapis.com/oauth2/v2/userinfo"

    @classmethod
    def get_client_id(cls) -> str:
        return os.getenv("GOOGLE_CLIENT_ID", "").strip()

    @classmethod
    def get_client_secret(cls) -> str:
        return os.getenv("GOOGLE_CLIENT_SECRET", "").strip()

    @classmethod
    def is_configured(cls) -> bool:
        """True when both GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET are set."""
        return bool(cls.get_client_id() and cls.get_client_secret())

    @classmethod
    def build_auth_url(cls, redirect_uri: str, state: str) -> str:
        """
        Builds the Google consent screen URL.

        Args:
            redirect_uri: Absolute backend callback URL (must match the URI
                registered in Google Cloud Console EXACTLY).
            state: Opaque value Google echoes back; carries the frontend
                callback page the browser should return to after auth.
        """
        params = {
            "client_id": cls.get_client_id(),
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": "openid email profile",
            "access_type": "offline",
            "prompt": "select_account",
            "state": state,
        }
        return f"{cls.AUTH_URL}?{urllib.parse.urlencode(params)}"

    @classmethod
    def exchange_code(cls, code: str, redirect_uri: str) -> Dict:
        """
        Exchanges the authorization code for an access/id token payload.
        The redirect_uri MUST byte-match the one used in build_auth_url().
        """
        data = urllib.parse.urlencode({
            "code": code,
            "client_id": cls.get_client_id(),
            "client_secret": cls.get_client_secret(),
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }).encode("utf-8")

        req = urllib.request.Request(
            cls.TOKEN_URL,
            data=data,
            headers={"Content-Type": "application/x-www-form-urlencoded",
                     "User-Agent": "Harvesta/1.0"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as e:
            logger.error(f"Google token exchange failed: {e}")
            raise GoogleServiceError("Failed to exchange authorization code with Google.")

    @classmethod
    def get_user_info(cls, access_token: str) -> Dict:
        """
        Fetches the verified Google profile using the access token.
        Returns dict with: id (google sub), email, verified_email, name, picture.
        """
        req = urllib.request.Request(
            cls.USERINFO_URL,
            headers={"Authorization": f"Bearer {access_token}",
                     "User-Agent": "Harvesta/1.0"},
        )
        try:
            with urllib.request.urlopen(req, timeout=15) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as e:
            logger.error(f"Google userinfo fetch failed: {e}")
            raise GoogleServiceError("Failed to fetch Google user profile.")

    @classmethod
    def get_redirect_uri(cls, request_base_url: str) -> str:
        """
        Resolves the exact backend callback URL.
        Prefers the explicit GOOGLE_REDIRECT_URI env var (required behind
        proxies such as Render, where the raw request base may be internal);
        otherwise derives it from the incoming request base URL.
        """
        configured = os.getenv("GOOGLE_REDIRECT_URI", "").strip()
        if configured:
            return configured
        return f"{request_base_url.rstrip('/')}/api/auth/google/callback"
