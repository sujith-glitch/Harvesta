# Harvesta — Smart Agriculture AI: Production Deployment Guide

This guide deploys the full stack:

| Layer | Host | URL |
| --- | --- | --- |
| Frontend (React + Vite) | Vercel | https://harvesta-alpha.vercel.app |
| Backend (FastAPI) | Render (free plan) | https://smart-agriculture-api.onrender.com |
| Database | Supabase PostgreSQL | pooler URL kept in Render env vars |

The root `vercel.json` proxies all `/api/*` requests from the Vercel site to the
Render backend, so the browser only ever talks to one origin (no CORS issues,
no `VITE_API_BASE_URL` needed in production).

---

## STEP 0 — Fix the backend 503 first (IMPORTANT)

If `https://smart-agriculture-api.onrender.com/api/health` returns **503 with
`x-render-routing: hibernate-wake-error`**, the service is failing to boot.
Work through this checklist in order:

1. **`JWT_SECRET_KEY` must be set on Render.** The backend refuses to start in
   production with the development default while `DATABASE_URL` is set.
   Generate one:
   ```
   python -c "import secrets; print(secrets.token_hex(32))"
   ```
   Render Dashboard → your service → Environment → add `JWT_SECRET_KEY`.
2. **Un-pause Supabase.** Free Supabase projects pause after ~7 idle days and
   the backend cannot reach `DATABASE_URL`. Supabase dashboard → your project →
   Restore. (After un-pausing, redeploy the Render service once.)
3. **Redeploy** after any env change: Render Dashboard → Manual Deploy →
   Deploy latest commit. Watch the deploy logs for the boot error.

Verify with: `curl https://smart-agriculture-api.onrender.com/api/health` →
`{"status":"ok",...}`.

---

## STEP 1 — Deploy the backend on Render

Render Dashboard → **New → Blueprint** → select this repository (`Harvesta`).
Render reads `render.yaml` (service name `smart-agriculture-api`, start command
`uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`, health check
`/api/health`).

### Required environment variables (Render → Environment)

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | Supabase **pooler** URL: `postgresql://postgres.<ref>:<pwd>@aws-0-<region>.pooler.supabase.com:6543/postgres` |
| `JWT_SECRET_KEY` | Strong random secret (see STEP 0) — **required** |
| `FRONTEND_URL` | `https://harvesta-alpha.vercel.app` |
| `RESEND_API_KEY` | API key from https://resend.com (email verification mail) |
| `RESEND_FROM_EMAIL` | e.g. `Harvesta <onboarding@resend.dev>` or your verified domain |
| `GOOGLE_CLIENT_ID` | from STEP 4 |
| `GOOGLE_CLIENT_SECRET` | from STEP 4 |
| `GOOGLE_REDIRECT_URI` | `https://smart-agriculture-api.onrender.com/api/auth/google/callback` |
| `LOCAL_AI_MODE` | `offline` (default; Render cannot host Ollama) |

Optional: `CORS_EXTRA_ORIGINS` — comma-separated extra origins. The Vercel
production domain is already allowed by default; same-origin proxying means
CORS only matters for direct API calls.

---

## STEP 2 — Deploy the frontend on Vercel

Vercel → **Add New → Project** → import the **same GitHub repository** with
these settings (the root `vercel.json` already encodes them):

- Framework Preset: **Vite**
- Root Directory: **repo root** (NOT `frontend/` — the build command cds into it)
- Build Command: `cd frontend && npm install && npm run build`
- Output Directory: `frontend/dist`
- Environment Variables: none required. Do **not** set `VITE_API_BASE_URL`;
   leaving it unset makes the site call `/api/*` on its own origin, which
   `vercel.json` rewrites to the Render backend.

Every push to `main` redeploys automatically.

---

## STEP 3 — Email delivery (Resend)

1. Create a free account at https://resend.com and copy the API key.
2. (Optional, recommended) Verify your own domain in Resend and use it in
   `RESEND_FROM_EMAIL`. Without a verified domain you can still send from
   `onboarding@resend.dev` in test mode.
3. Set `RESEND_API_KEY` + `RESEND_FROM_EMAIL` on Render. Legacy Gmail SMTP
   (`SMTP_*` variables) also still works as a fallback.

---

## STEP 4 — Google login ("Continue with Google")

1. Google Cloud Console → **APIs & Services → OAuth consent screen** →
   External → add your Google account as a test user.
2. **Credentials → Create Credentials → OAuth client ID** → type **Web
   application**.
3. Authorized redirect URIs — add **exactly** (no trailing slash):
   ```
   https://smart-agriculture-api.onrender.com/api/auth/google/callback
   ```
   and for local development also `http://localhost:8000/api/auth/google/callback`.
4. Copy the Client ID and Secret into Render env vars
   (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`) and redeploy.
5. The **Continue with Google** button appears on the login page only when
   `GET /api/auth/google/status` reports `configured: true`, so the site hides
   it gracefully until this step is complete.

Flow: login button → backend `/api/auth/google/login` → Google consent →
backend `/api/auth/google/callback` (creates or links the farmer account,
issues the app JWT) → browser lands on
`https://harvesta-alpha.vercel.app/auth/google/callback?token=...` → dashboard.
Existing farmer accounts are matched by email and linked automatically; new
Google users get a verified account with a random unusable password.

---

## STEP 5 — Post-deployment verification

- [ ] `https://smart-agriculture-api.onrender.com/api/health` → `{"status":"ok"}`
- [ ] `https://harvesta-alpha.vercel.app` loads the login page without console errors
- [ ] Signup → four-digit code email arrives (Resend) → account created
- [ ] Login → dashboard renders farm/crop data
- [ ] `Continue with Google` button visible (after STEP 4) → round trip lands in dashboard
- [ ] Forgot-password link email arrives

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| 503 `hibernate-wake-error` on the API | STEP 0 checklist: `JWT_SECRET_KEY` set? Supabase un-paused? |
| "Failed to fetch" on the site | The Render backend is down (see above). The frontend itself is fine. |
| Google button hidden on login page | `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET` missing on Render, or backend unreachable. Check `/api/auth/google/status`. |
| Google error `redirect_uri_mismatch` | The URI in Google Cloud Console must byte-match `GOOGLE_REDIRECT_URI` (see STEP 4). |
| Verification emails not arriving | Check `RESEND_API_KEY`, sender domain verification, and Render logs. |
| Render deploy succeeds but health check fails | Read the boot log: usually a missing `JWT_SECRET_KEY` or unreachable `DATABASE_URL`. |
