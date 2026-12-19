"""
Database connection, session management, and startup schema migration helper.
Supports SQLite for local development (default) and PostgreSQL in production
via the DATABASE_URL environment variable.
"""

import os
import logging
from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

try:
    from dotenv import load_dotenv

    # Load backend-only configuration before DATABASE_URL is read. Existing
    # process environment variables (tests and hosting dashboards) still win.
    _backend_env = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".env"))
    _root_env = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".env"))
    if os.path.exists(_backend_env):
        load_dotenv(_backend_env, override=False)
    if os.path.exists(_root_env):
        load_dotenv(_root_env, override=False)
except ImportError:
    pass

logger = logging.getLogger(__name__)

# Workspace root paths (used by the local SQLite fallback)
WORKSPACE_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))

# Serverless hosts (Vercel) run on a read-only filesystem where /tmp is the
# only writable directory; the SQLite fallback must live there. Data stored in
# /tmp is ephemeral per function instance — set DATABASE_URL (managed
# PostgreSQL such as Supabase/Neon) for durable serverless storage.
if os.getenv("VERCEL"):
    DATA_DIR = "/tmp/harvesta-data"
else:
    DATA_DIR = os.path.join(WORKSPACE_ROOT, "data")
os.makedirs(DATA_DIR, exist_ok=True)

# Production deployments set DATABASE_URL (e.g. Render PostgreSQL).
# When unset or empty, fall back to the existing local SQLite file so
# local development keeps working exactly as before.
SQLALCHEMY_DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# Prisma-style SQLite URLs ("file:./dev.db") are normalized into proper
# SQLAlchemy sqlite:/// URLs so a misconfigured DATABASE_URL can never crash
# the import of this module.
if SQLALCHEMY_DATABASE_URL.startswith("file:"):
    _file_path = SQLALCHEMY_DATABASE_URL[len("file:"):]
    SQLALCHEMY_DATABASE_URL = f"sqlite:///{_file_path}"
    logger.info("Normalized Prisma-style DATABASE_URL to a SQLite URL.")

# SQLite fallback location (always defined: the engine fallback below uses it
# even when DATABASE_URL initially points at PostgreSQL).
DB_PATH = os.path.join(DATA_DIR, "smart_agriculture.db")

if SQLALCHEMY_DATABASE_URL:
    # Render/heroku style URLs may omit the driver scheme segment
    if SQLALCHEMY_DATABASE_URL.startswith("postgres://"):
        SQLALCHEMY_DATABASE_URL = SQLALCHEMY_DATABASE_URL.replace(
            "postgres://", "postgresql://", 1
        )
    logger.info("Using external database from DATABASE_URL environment variable.")
else:
    SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"
    if os.getenv("VERCEL"):
        logger.info(
            "DATABASE_URL not set on Vercel - using per-instance SQLite at %s. "
            "Set DATABASE_URL for durable storage across instances.",
            DB_PATH,
        )
    else:
        logger.info("DATABASE_URL not set - using local SQLite database.")

IS_SQLITE = SQLALCHEMY_DATABASE_URL.startswith("sqlite")


def _with_available_driver(url: str) -> str:
    """
    Ensures the PostgreSQL URL names a driver that is actually installed.

    SQLAlchemy 2.1 defaults the ``postgresql://`` scheme to the psycopg 3
    dialect; when only psycopg2 is present in the runtime the URL is rewritten
    to ``postgresql+psycopg2://`` (and vice versa) so engine creation never
    fails on a missing driver. SQLite URLs pass through unchanged.
    """
    if not url.startswith("postgresql"):
        return url
    if "+psycopg2" in url or "+psycopg" in url:
        return url  # Driver already pinned explicitly.
    try:
        import psycopg  # noqa: F401  (psycopg 3 available)
        return url
    except ImportError:
        pass
    try:
        import psycopg2  # noqa: F401  (legacy driver available)
        return url.replace("postgresql://", "postgresql+psycopg2://", 1)
    except ImportError:
        return url


# SQLite needs check_same_thread=False for FastAPI multithreading;
# PostgreSQL engines must not receive SQLite-specific connect args.
def _create_engines(url):
    url = _with_available_driver(url)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False}, pool_pre_ping=True)
    # Supabase pooler connections can be closed while the app is idle. Recycle
    # them before the provider's idle timeout and ping them before each use.
    return create_engine(url, pool_pre_ping=True, pool_recycle=300)

try:
    engine = _create_engines(SQLALCHEMY_DATABASE_URL)
except Exception as engine_error:
    # A missing database driver or an invalid DATABASE_URL must never keep the
    # whole API service from booting: fall back to per-instance SQLite so the
    # health check and non-database endpoints stay available while the
    # configuration is fixed.
    logger.error(
        "Could not create the database engine for %s (%s). Falling back to "
        "per-instance SQLite at /tmp; set DATABASE_URL to a reachable managed "
        "PostgreSQL for durable storage.",
        SQLALCHEMY_DATABASE_URL.split("@")[-1] if "@" in SQLALCHEMY_DATABASE_URL else "database",
        engine_error,
    )
    engine = _create_engines(f"sqlite:///{DB_PATH}")
    SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"
    IS_SQLITE = True

if not IS_SQLITE:
    # Boot-time connectivity probe: a paused/deleted managed database (the
    # pooler resolves but rejects the tenant) must not break every request.
    # When the probe fails the service degrades to per-instance SQLite; the
    # next cold start re-probes, so fixing (or resuming) the database restores
    # it automatically without a redeploy.
    try:
        with engine.connect() as probe_conn:
            probe_conn.execute(text("SELECT 1"))
        logger.info("Database connectivity probe OK.")
    except Exception as probe_error:
        logger.error(
            "DATABASE_URL is not reachable (%s). Falling back to per-instance "
            "SQLite at /tmp — resume the managed database or update "
            "DATABASE_URL, then redeploy (or wait for the next cold start).",
            probe_error,
        )
        engine = _create_engines(f"sqlite:///{DB_PATH}")
        SQLALCHEMY_DATABASE_URL = f"sqlite:///{DB_PATH}"
        IS_SQLITE = True

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

Base = declarative_base()

def get_db():
    """FastAPI Dependency yielding a SQLAlchemy database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _postgres_column_is_nullable(conn, table_name: str, column_name: str) -> bool:
    """Returns True if the column exists and is nullable on PostgreSQL."""
    result = conn.execute(
        text(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_name = :table_name AND column_name = :column_name"
        ),
        {"table_name": table_name, "column_name": column_name},
    )
    row = result.fetchone()
    if row is None:
        return True  # Column/table does not exist yet; nothing to relax.
    return str(row[0]).lower() == "yes"


def sync_database_schema():
    """
    Safely inspects and migrates existing tables WITHOUT destroying any data.

    - SQLite (local dev): adds missing columns via PRAGMA inspection.
    - PostgreSQL (production): creates new tables happen via Base.metadata.create_all();
      this routine only relaxes constraints on EXISTING tables (e.g. makes legacy
      latitude/longitude columns nullable) using idempotent ALTER statements.

    Reproducible: safe to run on every startup; every statement is guarded by a
    check so it applies at most once per database state.
    """
    if not IS_SQLITE:
        # --- PostgreSQL / production migrations (idempotent, non-destructive) ---
        try:
            with engine.begin() as conn:
                # Phase 2A: latitude/longitude are no longer collected from farmers.
                # Existing production rows keep their stored values; new rows store NULL.
                for column in ("latitude", "longitude"):
                    if not _postgres_column_is_nullable(conn, "field_analysis_history", column):
                        conn.execute(
                            text(
                                f"ALTER TABLE field_analysis_history "
                                f"ALTER COLUMN {column} DROP NOT NULL"
                            )
                        )
                        logger.info(
                            "Migrated PostgreSQL table 'field_analysis_history': "
                            f"Made '{column}' nullable."
                        )
                # Phase B: Ensure role column exists on users table
                try:
                    conn.execute(
                        text("ALTER TABLE users ADD COLUMN IF NOT EXISTS role VARCHAR(50) DEFAULT 'farmer' NOT NULL")
                    )
                    conn.execute(
                        text("ALTER TABLE users ADD COLUMN IF NOT EXISTS verification_attempts INTEGER DEFAULT 0 NOT NULL")
                    )
                    # Google OAuth 2.0 identity columns (nullable; existing rows unaffected)
                    conn.execute(
                        text("ALTER TABLE users ADD COLUMN IF NOT EXISTS google_sub VARCHAR(255)")
                    )
                    conn.execute(
                        text("ALTER TABLE users ADD COLUMN IF NOT EXISTS auth_provider VARCHAR(50)")
                    )
                    # Keep lookup fast when linking a returning Google account.
                    conn.execute(
                        text("CREATE INDEX IF NOT EXISTS ix_users_google_sub ON users (google_sub)")
                    )
                except Exception as e:
                    logger.debug(f"PostgreSQL users column check: {e}")
        except Exception as e:
            logger.error(f"Error executing PostgreSQL schema migration: {e}")
        return

    try:
        with engine.begin() as conn:
            # --- users table migration ---
            result = conn.execute(text("PRAGMA table_info(users)"))
            columns = [row[1] for row in result.fetchall()]

            if columns:
                if "role" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN role VARCHAR(50) DEFAULT 'farmer'"))
                    logger.info("Migrated SQLite table 'users': Added 'role'.")
                if "verification_token_hash" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN verification_token_hash VARCHAR(255)"))
                    logger.info("Migrated SQLite table 'users': Added 'verification_token_hash'.")
                if "verification_token_expires_at" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN verification_token_expires_at DATETIME"))
                    logger.info("Migrated SQLite table 'users': Added 'verification_token_expires_at'.")
                if "verification_sent_at" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN verification_sent_at DATETIME"))
                    logger.info("Migrated SQLite table 'users': Added 'verification_sent_at'.")
                if "verification_attempts" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN verification_attempts INTEGER DEFAULT 0 NOT NULL"))
                    logger.info("Migrated SQLite table 'users': Added 'verification_attempts'.")
                if "reset_token_hash" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN reset_token_hash VARCHAR(255)"))
                    logger.info("Migrated SQLite table 'users': Added 'reset_token_hash'.")
                if "reset_token_expires_at" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN reset_token_expires_at DATETIME"))
                    logger.info("Migrated SQLite table 'users': Added 'reset_token_expires_at'.")
                if "reset_sent_at" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN reset_sent_at DATETIME"))
                    logger.info("Migrated SQLite table 'users': Added 'reset_sent_at'.")
                if "google_sub" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN google_sub VARCHAR(255)"))
                    logger.info("Migrated SQLite table 'users': Added 'google_sub'.")
                if "auth_provider" not in columns:
                    conn.execute(text("ALTER TABLE users ADD COLUMN auth_provider VARCHAR(50)"))
                    logger.info("Migrated SQLite table 'users': Added 'auth_provider'.")

            # --- field_analysis_history table migration (SQLite batch-alter) ---
            _migrate_sqlite_field_analysis(conn)

    except Exception as e:
        logger.error(f"Error executing database schema migration: {e}")


_FAH_TABLE = "field_analysis_history"
_FAH_LEGACY = "field_analysis_history_legacy"


def _sqlite_table_exists(conn, table_name: str) -> bool:
    row = conn.execute(
        text("SELECT name FROM sqlite_master WHERE type='table' AND name=:n"),
        {"n": table_name},
    ).fetchone()
    return row is not None


def _sqlite_columns(conn, table_name: str):
    """Returns [(name, notnull_flag), ...] for a SQLite table."""
    rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
    # PRAGMA row shape: (cid, name, type, notnull, dflt_value, pk)
    return [(row[1], row[3]) for row in rows]


def _ensure_fah_indexes(conn) -> None:
    """Creates the model-declared indexes if missing (idempotent).

    Indexes are created separately from the table because a renamed legacy
    table temporarily holds the original index names.
    """
    from sqlalchemy.schema import CreateIndex

    from backend.app.models import FieldAnalysisHistory

    existing = {row[1] for row in conn.execute(text(f"PRAGMA index_list({_FAH_TABLE})")).fetchall()}
    for index in FieldAnalysisHistory.__table__.indexes:
        if index.name and index.name not in existing:
            ddl = str(CreateIndex(index).compile(bind=engine))
            # Make re-runnable even if a stale same-named index lingers.
            ddl = ddl.replace("CREATE UNIQUE INDEX", "CREATE UNIQUE INDEX IF NOT EXISTS")
            ddl = ddl.replace("CREATE INDEX", "CREATE INDEX IF NOT EXISTS")
            conn.execute(text(ddl))
            logger.info(f"Migrated SQLite: ensured index '{index.name}'.")


def _migrate_sqlite_field_analysis(conn) -> None:
    """
    Relaxes legacy NOT NULL constraints on latitude/longitude WITHOUT losing
    any history rows.

    SQLite cannot ALTER COLUMN, so the standard batch-alter recipe is used:
    rename -> recreate per current model -> copy every row -> drop old table.

    NOTE on atomicity: Python's sqlite3 driver implicitly commits around DDL,
    so this routine is written to be *self-healing*: if an interrupted prior
    attempt leaves a *_legacy table behind, it is detected and finished (or
    rolled back to the original table) safely on the next startup.
    Idempotent: no-ops once columns are already nullable.
    """
    from sqlalchemy.schema import CreateTable

    from backend.app.models import FieldAnalysisHistory

    # --- Recovery pass: finish or undo an interrupted rebuild ---
    if _sqlite_table_exists(conn, _FAH_LEGACY):
        if _sqlite_table_exists(conn, _FAH_TABLE):
            logger.warning(
                f"Recovering interrupted migration: merging '{_FAH_LEGACY}' rows "
                f"back into '{_FAH_TABLE}'."
            )
            current_names = {name for name, _ in _sqlite_columns(conn, _FAH_TABLE)}
            common = [name for name, _ in _sqlite_columns(conn, _FAH_LEGACY) if name in current_names]
            collist = ", ".join(common)
            conn.execute(text(
                f"INSERT INTO {_FAH_TABLE} ({collist}) "
                f"SELECT {collist} FROM {_FAH_LEGACY} "
                f"WHERE id NOT IN (SELECT id FROM {_FAH_TABLE})"
            ))
            conn.execute(text(f"DROP TABLE {_FAH_LEGACY}"))
        else:
            # Interrupted before the new table was created: restore original.
            logger.warning(
                f"Recovering interrupted migration: restoring '{_FAH_LEGACY}' "
                f"as '{_FAH_TABLE}'."
            )
            conn.execute(text(f"ALTER TABLE {_FAH_LEGACY} RENAME TO {_FAH_TABLE}"))

    # --- Fresh migration check ---
    column_defs = _sqlite_columns(conn, _FAH_TABLE)
    if not column_defs:
        return  # Table does not exist yet; create_all() will handle it.

    needs_rebuild = any(
        name in ("latitude", "longitude") and notnull == 1
        for name, notnull in column_defs
    )
    if not needs_rebuild:
        _ensure_fah_indexes(conn)
        return

    logger.info(
        "Migrating SQLite table 'field_analysis_history': relaxing NOT NULL on "
        "latitude/longitude (all existing rows are preserved)."
    )
    collist = ", ".join(name for name, _ in column_defs)

    conn.execute(text(f"ALTER TABLE {_FAH_TABLE} RENAME TO {_FAH_LEGACY}"))
    # Table-only DDL (no indexes): the renamed legacy table still owns the
    # original index names until it is dropped below.
    table_ddl = str(CreateTable(FieldAnalysisHistory.__table__).compile(bind=engine))
    conn.execute(text(table_ddl))
    conn.execute(text(
        f"INSERT INTO {_FAH_TABLE} ({collist}) "
        f"SELECT {collist} FROM {_FAH_LEGACY}"
    ))
    copied = conn.execute(text(f"SELECT COUNT(*) FROM {_FAH_TABLE}")).scalar()
    conn.execute(text(f"DROP TABLE {_FAH_LEGACY}"))
    _ensure_fah_indexes(conn)

    logger.info(
        f"Migrated SQLite table 'field_analysis_history': {copied} existing "
        "rows preserved; latitude/longitude are now nullable."
    )
