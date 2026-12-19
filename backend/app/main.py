from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

import os
import json
import logging
from pathlib import Path
from urllib.parse import parse_qs

logger = logging.getLogger(__name__)

from backend.app.database import Base, engine, sync_database_schema
from backend.app.routes.ai import router as ai_router
from backend.app.routes.weather import router as weather_router
from backend.app.routes.auth import router as auth_router
from backend.app.routes.history import router as history_router
from backend.app.routes.dashboard import router as dashboard_router
from backend.app.routes.farms import router as farms_router
from backend.app.routes.admin import router as admin_router
from backend.app.routes.notifications import router as notifications_router
from backend.app.routes.disease import router as disease_router
from backend.app.routes.chat import router as chat_router
from backend.app.routes.sensors import router as sensors_router
from backend.app.routes.account import router as account_router
from backend.app.routes.inventory import router as inventory_router
from backend.app.routes.reports import router as reports_router
from backend.app.routes.google_auth import router as google_auth_router

# Safely migrate SQLite schema for existing database files
sync_database_schema()

# Create database tables automatically on startup. A transient database
# outage (e.g. a paused Supabase project) must never keep the whole API
# service from booting — health checks stay available and data endpoints
# surface per-request errors until the database is reachable again.
try:
    Base.metadata.create_all(bind=engine)
except Exception as db_error:
    logger.error(
        "Database tables could not be created on startup (%s). Verify that "
        "DATABASE_URL points to a reachable database and redeploy.", db_error,
    )

app = FastAPI(
    title="Smart Agriculture AI Platform API",
    description="Backend API for Smart Agriculture AI Platform providing weather, IoT, ML crop insights, authentication with email verification, and persistent field analysis history.",
    version="1.0.0"
)

# Configure CORS so the React frontend can communicate with the FastAPI backend.
# Local development origins are always allowed; production origins come from
# environment configuration (FRONTEND_URL + optional comma-separated extras).
origins = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    # Known production frontend of this project. Additional origins come
    # from FRONTEND_URL / CORS_EXTRA_ORIGINS so preview domains work too.
    "https://harvesta-alpha.vercel.app",
]

frontend_url = os.getenv("FRONTEND_URL", "").strip().rstrip("/")
if frontend_url and frontend_url not in origins:
    origins.append(frontend_url)

extra_origins = os.getenv("CORS_EXTRA_ORIGINS", "")
for extra in extra_origins.split(","):
    cleaned = extra.strip().rstrip("/")
    if cleaned and cleaned not in origins:
        origins.append(cleaned)

app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    # Permit only localhost and RFC1918 private-network browser origins for
    # phone testing. Public deployments still use FRONTEND_URL/CORS_EXTRA_ORIGINS.
    allow_origin_regex=(
        r"^https?://(localhost|127\.0\.0\.1|10(?:\.\d{1,3}){3}|"
        r"192\.168(?:\.\d{1,3}){2}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2})"
        r"(?::\d+)?$"
    ),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class _OriginalPathRestorer:
    """
    Pure ASGI middleware that restores the original request path when Vercel
    routing rewrites forward it as a query parameter.

    On Vercel, `vercel.json` routes ``/api/foo?bar=1`` to the app as
    ``/api/index?path=foo`` (the original query string is merged in). The
    FastAPI router must see ``/api/foo``, so the forwarded ``path`` value is
    written back into the ASGI scope. When no ``path`` parameter is present —
    direct routing (the FastAPI framework preset) or local development — this
    middleware is a no-op.
    """

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http":
            restored = self._restored_path(scope)
            if restored is not None and scope.get("path") != restored:
                scope = dict(scope)
                scope["path"] = restored
                scope["raw_path"] = restored.encode("utf-8")
        await self.app(scope, receive, send)

    @staticmethod
    def _restored_path(scope):
        query_string = (scope.get("query_string") or b"").decode("utf-8", "replace")
        if query_string:
            forwarded = (parse_qs(query_string).get("path") or [""])[0]
            if forwarded:
                return "/api/" + forwarded.lstrip("/")
        return None


# Registered last so it wraps the CORS middleware: the original path must be
# restored before anything downstream (CORS, routing) observes the request.
app.add_middleware(_OriginalPathRestorer)

# Register API Routers
app.include_router(ai_router)
app.include_router(weather_router)
app.include_router(auth_router)
app.include_router(history_router)
app.include_router(dashboard_router)
app.include_router(farms_router)
app.include_router(admin_router)
app.include_router(notifications_router)
app.include_router(disease_router)
app.include_router(chat_router)
app.include_router(sensors_router)
app.include_router(account_router)
app.include_router(inventory_router)
app.include_router(reports_router)
app.include_router(google_auth_router)

# NOTE: no root ("/") route is defined on purpose. On Vercel this FastAPI app
# serves the built React frontend (frontend/dist) through app.frontend()
# below, and API routes always take priority over frontend files — a "/" JSON
# route would therefore shadow the site's index page.
@app.get("/api/health")
def get_health():
    return {
        "status": "ok",
        "service": "Smart Agriculture AI Platform"
    }

@app.get("/api/data-catalog")
def get_data_catalog():
    """Return public provenance metadata for the bundled starter datasets."""
    manifest_path = Path(__file__).resolve().parents[2] / "data" / "manifests" / "datasets.json"
    return {"datasets": json.loads(manifest_path.read_text(encoding="utf-8"))}

# --- Vercel full-stack serving ------------------------------------------------
# On Vercel this single FastAPI function handles every request: /api/* routes
# above plus the built React frontend in frontend/dist (API routes always take
# priority over frontend files, and the index.html fallback powers the SPA's
# client-side paths such as /auth/google/callback). Locally the Vite dev server
# on :5173 serves the frontend instead, so a missing local build directory
# must never break API-only development runs.
if hasattr(app, "frontend"):
    try:
        app.frontend(
            "/",
            directory="frontend/dist",
            fallback="index.html",
            check_dir=False,
        )
    except Exception as frontend_error:  # pragma: no cover - local-only safety
        logger.warning("Frontend serving unavailable: %s", frontend_error)
