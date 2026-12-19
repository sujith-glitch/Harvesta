"""
Vercel serverless entry point for the Harvesta FastAPI backend.

The project's Vercel deployment builds the React frontend with the Vite
framework preset (see vercel.json) and routes every ``/api/*`` request to
this single Python Serverless Function. The function imports the FastAPI
application from ``backend/app/main.py`` — the whole repository (backend
package, ML models and starter datasets) ships inside the function bundle.

Because Vercel rewrites can dispatch the function at its own path rather than
the originally requested one, ``vercel.json`` forwards the original API path
as the ``path`` query parameter, and ``_OriginalPathRestorer`` puts it back
into the ASGI scope before the FastAPI router runs. When the scope already
carries the original path (pass-through routing) the restorer is a no-op.
"""

import os
import sys
from urllib.parse import parse_qs

# The repository root must be importable so the absolute imports used by the
# backend package (backend.app.*, ml.*) resolve inside the function bundle.
_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from backend.app.main import app as backend_app  # noqa: E402


class _OriginalPathRestorer:
    """
    ASGI middleware that restores the original request path.

    The vercel.json rewrite sends ``/api/foo?bar=1`` to this function as
    ``/api/index?path=foo`` (Vercel merges the original query string). The
    FastAPI router must see ``/api/foo`` to match its routes, so the ``path``
    query parameter is written back into the ASGI scope. Some routing layers
    also expose the original path via headers; those are honored as a
    fallback, and a scope that already holds an ``/api/...`` path is left
    untouched.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            restored = self._original_path(scope)
            if restored is not None and scope.get("path") != restored:
                scope = dict(scope)
                scope["path"] = restored
                scope["raw_path"] = restored.encode("utf-8")
        await self.app(scope, receive, send)

    @staticmethod
    def _original_path(scope):
        # 1) path forwarded by the vercel.json rewrite (?path=:path*)
        #    The rewrite source is "/api/:path*", so the forwarded value is
        #    the part after "/api/" — rebuild the full original path.
        query_string = (scope.get("query_string") or b"").decode("utf-8", "replace")
        if query_string:
            forwarded = (parse_qs(query_string).get("path") or [""])[0]
            if forwarded:
                return "/api/" + forwarded.lstrip("/")

        # 2) original-path headers provided by some Vercel routing layers
        headers = {name.lower(): value for name, value in (scope.get("headers") or [])}
        for header in (b"x-vercel-original-path", b"x-vercel-rewrite", b"x-now-route"):
            raw = headers.get(header)
            if raw:
                decoded = raw.decode("utf-8", "replace")
                if decoded.startswith("/api/"):
                    return decoded

        # 3) pass-through routing already delivered the original path
        return None


app = _OriginalPathRestorer(backend_app)
