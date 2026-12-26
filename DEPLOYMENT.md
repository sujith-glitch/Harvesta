# Harvesta Deployment Guide — Vercel Services (Render Removed)

The entire Harvesta platform — FastAPI backend, React/Vite frontend, and the
bundled ML models — runs as **one Vercel project with two Services**. The old
Render backend (which slept after 15 minutes of inactivity and produced
"Failed to fetch" errors) has been removed completely.

**Live URL:** https://harvesta-alpha.vercel.app
**Health check:** https://harvesta-alpha.vercel.app/api/health

## Architecture

| Piece | Service | Build |
| --- | --- | --- |
| React/Vite SPA (`frontend/`) | `frontend` service (root `frontend/`, framework `vite`) | Vite build in a Node container; SPA deep links (`/auth/google/callback`, `/reset-password`) serve `index.html` |
| FastAPI API (`backend/`) | `backend` service (root `.`, entrypoint `backend.app.main:app`) | Python container with the full ML stack (pandas, scikit-learn, scipy) — the Services bundle limit (500 MB) fits it |
| ML models + datasets (`ml/`, `data/`) | bundled inside the backend service | loaded by the same absolute imports used locally |
| Routing | root `vercel.json` | `/api/*` → backend service (original path preserved); everything else → frontend service |

Every push to `main` auto-deploys both services.

## Repository configuration

| File | Purpose |
| --- | --- |
| `vercel.json` | `services` (frontend + backend roots, backend entrypoint) and `rewrites` (`/api/(.*)` → backend, catch-all → frontend) |
| `requirements.txt` (repo root) | Backend service runtime dependencies; both PostgreSQL drivers (`psycopg[binary]`, `psycopg2-binary`) are included so engine creation never fails on a missing driver |
| `backend/app/main.py` | FastAPI app; includes a path-restore middleware (no-op with Services routing) and non-fatal DB bootstrap |
| `backend/app/database.py` | Driver probe + boot-time connectivity probe: a paused/unreachable DATABASE_URL degrades to per-instance SQLite instead of 500s, and re-probes on the next cold start |

## Step 1 — Fix the database (IMPORTANT — currently degraded)

The project's `DATABASE_URL` points at a **paused Supabase project**
(`aws-0-ap-south-1.pooler.supabase.com`, tenant `postgres.dsddhvodoixlzzqjzvny`).
The pooler rejects the connection with *"tenant/user not found"*, so the app
currently runs on the per-instance SQLite fallback: login/signup work, but
**data resets whenever the function instance recycles**.

To get durable storage, choose one:

1. **Resume the Supabase project** (supabase.com dashboard → project →
   *Restore*). The app re-probes on the next cold start — no redeploy needed.
2. **Or update `DATABASE_URL`** (Vercel → project `harvesta` → Settings →
   Environment Variables) to any live managed PostgreSQL pooler URL, then
   redeploy.

## Step 2 — Environment Variables (Vercel Dashboard)

Vercel → project `harvesta` → **Settings → Environment Variables**:

| Variable | Required | Value |
| --- | --- | --- |
| `DATABASE_URL` | See Step 1 | Live managed PostgreSQL pooler URL |
| `JWT_SECRET_KEY` | Strongly recommended | `python -c "import secrets; print(secrets.token_hex(32))"` — currently the dev default is used with a loud warning in the logs |
| `FRONTEND_URL` | Recommended | `https://harvesta-alpha.vercel.app` (verification/reset email links) |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | For Google login | From Google Cloud Console (Step 3) |
| `RESEND_API_KEY` / `RESEND_FROM_EMAIL` | For emails | Free tier at https://resend.com (recommended on Vercel; Gmail SMTP also works). Without any email transport the server runs in **offline mode** — no email leaves the server, which is why the verification email "never arrives". Full walkthrough: `docs/LOGIN_SETUP_GUIDE.md` |

After adding variables, redeploy once (Deployments → latest → ⋯ → Redeploy).

## Step 3 — Google OAuth 2.0 (Continue with Google)

1. Google Cloud Console → APIs & Services → Credentials → **Create Credentials
   → OAuth client ID**, type **Web application**.
2. **Authorized redirect URI:**
   `https://harvesta-alpha.vercel.app/api/auth/google/callback`
   (remove the old Render callback — it is no longer used).
3. Copy the client ID/secret into the Vercel environment variables.
4. The "Continue with Google" button **appears automatically** on the login
   screen once `GET /api/auth/google/status` returns `configured: true`.
   Until then the whole Google section stays **hidden** — farmers never see
   a configuration error. When it is visible, clicking it starts the OAuth
   flow using the Google account already signed in to the browser — no
   password needed.

## Verify a deployment

```bash
curl https://harvesta-alpha.vercel.app/api/health
# {"status":"ok","service":"Smart Agriculture AI Platform"}
```

## Troubleshooting

| Symptom | Cause / Fix |
| --- | --- |
| Signup/login works, data disappears later | DATABASE_URL unreachable → per-instance SQLite fallback. Resume/replace the database (Step 1). |
| 500s on every request | Inspect logs (Vercel → project → Logs, filter `service=backend`); the backend reports the exact failing import or DB error. |
| "Continue with Google" button not visible on login | `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` not set (`/api/auth/google/status` → `configured: false`) — the button is hidden until they exist. Add them (Step 3) and redeploy; the button then appears by itself. |
| Verification / reset email never arrives | No email transport configured (offline mode). Set `RESEND_API_KEY` (recommended) or Gmail SMTP `SMTP_USERNAME`/`SMTP_PASSWORD` — see `docs/LOGIN_SETUP_GUIDE.md`. The registration screen shows an "Offline mode" banner when this is the case. |
| Google login `redirect_uri_mismatch` | Redirect URI in Google Cloud Console must match `https://harvesta-alpha.vercel.app/api/auth/google/callback`. |
| Disease scan photo disappears | Scans save to `/tmp` per instance. Enable `SUPABASE_STORAGE_ENABLED` for durable storage. |
| Build fails | Deployments → failed build → logs; the frontend service builds with `npm install && npm run build` inside `frontend/`. |

## Local Development (unchanged)

```bash
# Terminal 1 — API on :8000 (backend/requirements.txt, local SQLite)
uvicorn backend.app.main:app --reload

# Terminal 2 — Vite dev server on :5173 (proxies /api)
cd frontend && npm run dev
```
