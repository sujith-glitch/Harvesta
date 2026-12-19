# Harvesta Deployment Guide — Vercel Full-Stack (Render Removed)

This guide deploys the entire Harvesta platform — FastAPI backend, React/Vite
frontend, and the bundled ML models — as **one Vercel project**. The old
Render backend (which slept after 15 minutes of inactivity and produced
"Failed to fetch" errors) has been removed completely.

## Architecture

| Piece | Where it runs |
| --- | --- |
| React/Vite SPA (`frontend/`) | Built during deploy, served from the Vercel CDN via `app.frontend()` in `backend/app/main.py` |
| FastAPI API (`backend/`) | One Vercel Function (Python runtime, Fluid compute) — entrypoint `backend.app.main:app` (set in `pyproject.toml`) |
| ML models (`ml/models/*.joblib`) | Bundled inside the function |
| Starter datasets (`data/`) | Bundled inside the function |
| Database | PostgreSQL via `DATABASE_URL` when set; otherwise per-instance SQLite in `/tmp` (ephemeral on serverless) |

**Live URL:** https://harvesta-alpha.vercel.app
**Health check:** https://harvesta-alpha.vercel.app/api/health

Repo configuration files:

| File | Purpose |
| --- | --- |
| `pyproject.toml` | `tool.vercel.entrypoint` (FastAPI app), build script (`cd frontend && npm install && npm run build`), static CDN settings |
| `vercel.json` | Function config: `maxDuration: 60`, `memory: 2048`, bundle `excludeFiles` |
| `requirements.txt` | Serverless runtime dependencies (Vercel detects FastAPI here) |
| `backend/app/main.py` | `app.frontend("/", directory="frontend/dist", fallback="index.html")` — SPA paths like `/auth/google/callback` serve `index.html`; `/api/*` routes always take priority |

## Step 1 — Environment Variables (Vercel Dashboard)

Vercel → your `harvesta` project → **Settings → Environment Variables**.
Add each for Production (and Preview if you want it there too):

| Variable | Required | Value |
| --- | --- | --- |
| `JWT_SECRET_KEY` | Strongly recommended | `python -c "import secrets; print(secrets.token_hex(32))"` — the app refuses the dev default **if** `DATABASE_URL` is also set |
| `DATABASE_URL` | Optional but recommended | Managed PostgreSQL pooler URL (Supabase/Neon). Without it the app uses per-instance SQLite in `/tmp` — accounts/data disappear when the instance recycles |
| `FRONTEND_URL` | Recommended | `https://harvesta-alpha.vercel.app` (used in verification/reset email links) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | For Google login | From Google Cloud Console (Step 2) |
| `GOOGLE_REDIRECT_URI` | With Google login | `https://harvesta-alpha.vercel.app/api/auth/google/callback` |
| `RESEND_API_KEY` / `RESEND_FROM_EMAIL` | For emails | Free tier at https://resend.com; `onboarding@resend.dev` works for sandbox testing |

After adding variables, redeploy once: Deployments → latest → ⋯ → **Redeploy**.

## Step 2 — Google OAuth 2.0 (Continue with Google)

1. Google Cloud Console → APIs & Services → Credentials → **Create Credentials → OAuth client ID**, type **Web application**.
2. **Authorized redirect URI:** `https://harvesta-alpha.vercel.app/api/auth/google/callback`
   (the old Render callback `https://smart-agriculture-api.onrender.com/...` is no longer used — remove it).
3. Copy the client ID/secret into the Vercel environment variables from Step 1.
4. The "Continue with Google" button only appears on the login screen when
   both `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` are set (check via
   `GET /api/auth/google/status`).

## Step 3 — Deploy

The project is Git-linked to `sujith-glitch/Harvesta`: **every push to `main`
auto-deploys**. Verify after a deploy:

```bash
curl https://harvesta-alpha.vercel.app/api/health
# {"status":"ok","service":"Smart Agriculture AI Platform"}
```

## Troubleshooting

| Symptom | Cause / Fix |
| --- | --- |
| First request after idle takes a few seconds | Normal serverless cold start (seconds, vs Render's 50s+ wake-up). Fluid compute keeps instances warm. |
| Signup/login works, data disappears later | `DATABASE_URL` not set → ephemeral `/tmp` SQLite. Add a managed Postgres URL in Vercel env. |
| "Continue with Google" button not shown | `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` not set in Vercel env (`/api/auth/google/status` returns `configured: false`). |
| Google login fails with `redirect_uri_mismatch` | The redirect URI in Google Cloud Console differs from `https://harvesta-alpha.vercel.app/api/auth/google/callback`. |
| Password reset / verification emails fail | Set `RESEND_API_KEY` and `RESEND_FROM_EMAIL` (or the SMTP_* variables). |
| Disease scan photo disappears | On Vercel, scans save to `/tmp` per instance. Enable `SUPABASE_STORAGE_ENABLED` for durable storage. |
| 500s on API calls | Check logs: Vercel dashboard → project → **Logs**, filter by path. |
| Build fails | Deployments → failed build → logs; the frontend build is `cd frontend && npm install && npm run build`. |

## Local Development (unchanged)

```bash
# Terminal 1 — API on :8000 (uses backend/requirements.txt, local SQLite)
uvicorn backend.app.main:app --reload

# Terminal 2 — Vite dev server on :5173 (proxies /api)
cd frontend && npm run dev
```

The Vite dev server and the deployed site both call the API with relative
`/api/*` paths, so no configuration difference exists between local and
production.
