# Harvesta Login & Email Setup Guide (Simple English)

This guide fixes the two most common login problems:

1. **"I registered but the verification email never arrived."**
2. **"Where is the 'Continue with Google' button?"**

Both work already — they just need one-time configuration on the server.

---

## 1. Why your email never arrived

The backend can only send a real email when an email transport is configured
(either **Gmail SMTP** or **Resend**). When neither is configured, the server runs in
**offline mode**: the verification code / reset link is **simulated** (printed only in the
backend console) and **no email leaves the server**. That is exactly why nothing
arrived in your inbox.

### How to check which mode you are in

- Sign up once in the app. The registration screen now shows a banner:
  - *"Offline mode (no SMTP configured)"* → no transport configured.
  - No banner → email is being sent; also check the **Spam** folder.
- Every signup / resend / forgot-password API response now includes
  `"email_delivery": "offline" | "smtp" | "resend"` so you can see the transport.

### Quick local test without any email setup

Add this to `backend/.env`:

```bash
DEV_SHOW_CODES=true
```

In offline mode the four-digit verification code is then displayed directly on the
registration screen (and the forgot-password screen shows an "Open Password Reset
Page" button), so you can finish registration locally without a mailbox.
**Never enable this in production** — it reveals codes in the API response.

---

## 2. Make real emails arrive — Gmail SMTP (5 minutes)

Gmail no longer accepts your normal account password for apps. You must create a
16-character **App Password**:

1. Open **myaccount.google.com/security** with the Google account you want to
   send emails from.
2. Turn on **2-Step Verification** (required — App Passwords appear only after this).
3. Search for **App passwords** (or open
   `myaccount.google.com/apppasswords`), name it e.g. `Harvesta`, and **Create**.
4. Google shows a **16-character password** (like `abcd efgh ijkl mnop`).
   Copy it WITHOUT spaces.
5. Create `backend/.env` (copy `backend/.env.example`) and fill:

   ```bash
   SMTP_HOST=smtp.gmail.com
   SMTP_PORT=587
   SMTP_USERNAME=your_gmail_address@gmail.com
   SMTP_PASSWORD=your16charapppassword
   SMTP_FROM_EMAIL=your_gmail_address@gmail.com
   SMTP_DELIVERY_ENABLED=true
   FRONTEND_URL=http://localhost:5173
   ```

6. Restart the backend. Registration codes, password resets and alert emails now
   arrive in the user's inbox (tell users to also check **Spam** the first time and
   click "Report not spam").

**Verify your setup any time:**

```bash
python backend/scripts/test_smtp_config.py
```

### On Vercel (production)

Gmail SMTP works but has a 500-mails/day limit; the recommended production option is
**Resend**:

1. Create a free account at **resend.com** and verify a sender domain (or use the
   sandbox sender `onboarding@resend.dev` for testing).
2. Create an API key.
3. In Vercel → project `harvesta` → Settings → Environment Variables, add
   `RESEND_API_KEY` (and optionally `RESEND_FROM_EMAIL`).
4. Redeploy once.

---

## 3. "Continue with Google" — one-time setup

What this button does (after setup):

- If your Google account is **already signed in** in this browser, clicking it logs
  you in **without asking for any password** — Google just asks which account to use.
- If your Google account is **not** signed in, Google asks for your **Google email +
  Google password** (Harvesta never sees the password — only Google does).
- If you **forgot your Google password**: reset it first at **accounts.google.com**
  (Google's own "Forgot password?" flow, usually via a code to your recovery email/
  phone), then come back and click **Continue with Google** and sign in with the new
  Google password. After Google resets it, the new password works there immediately.

### Step-by-step (Google Cloud Console)

1. Open **console.cloud.google.com** (any Google account can create a free project).
2. Top bar → create/select a project, e.g. `harvesta`.
3. Menu → **APIs & Services → OAuth consent screen**:
   - User type: **External**, fill the app name (`Harvesta`) and your email, Save.
   - While the app is in *Testing* mode, add the Google emails you want to allow
     under **Test users**, or later click **Publish app** for everyone.
4. Menu → **APIs & Services → Credentials → Create Credentials → OAuth client ID**,
   type **Web application**.
5. Under **Authorized redirect URIs** add BOTH:

   | Environment | Redirect URI |
   | --- | --- |
   | Local dev | `http://localhost:8000/api/auth/google/callback` |
   | Production (Vercel) | `https://harvesta-alpha.vercel.app/api/auth/google/callback` |

6. Copy the **Client ID** and **Client Secret**.
7. Local: put them into `backend/.env`:

   ```bash
   GOOGLE_CLIENT_ID=xxxxx.apps.googleusercontent.com
   GOOGLE_CLIENT_SECRET=yyyyy
   GOOGLE_REDIRECT_URI=http://localhost:8000/api/auth/google/callback
   ```

   (Set `GOOGLE_REDIRECT_URI` only if you want to pin it explicitly; otherwise the
   backend derives it from the request URL.)
8. Vercel: add the same `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` (and
   `GOOGLE_REDIRECT_URI` with the production URL) as environment variables, then
   redeploy.
9. Check: `GET /api/auth/google/status` → `{"configured": true}`. The
   **Continue with Google** button now appears on the login screen by itself
   (while it is not configured the whole section stays hidden, so farmers
   never see a setup error). The hint under it reads *"Uses the Google
   account already signed in to this browser — no password needed."*

---

## 4. Login options after setup — the full picture

| Situation | What you do |
| --- | --- |
| You created a Harvesta password (any password you chose — it can even be the same as your Gmail password if you want) | Login with **email + that password** |
| Google already signed in to the browser | Click **Continue with Google** → one click, no password |
| Google not signed in / password forgotten | Reset your Google password at accounts.google.com → come back → **Continue with Google** |
| Harvesta password forgotten | **Forgot Password?** → email link arrives → set new password → login with it |
| Resetting your Google password does **not** change your Harvesta password (they are separate) — use Forgot Password for the Harvesta one |

---

## 5. Local development quick reference

```bash
# Terminal 1 — backend (http://127.0.0.1:8000)
uvicorn backend.app.main:app --reload

# Terminal 2 — frontend (http://localhost:5173, proxies /api)
cd frontend && npm run dev
```

Useful env vars in `backend/.env`:

| Variable | Effect |
| --- | --- |
| `DEV_SHOW_CODES=true` | Offline mode shows the code / reset link on screen (dev only) |
| `SMTP_DELIVERY_ENABLED=false` | Force-disable sending even when SMTP is configured (tests use this) |
| `FRONTEND_URL` | Where email links point (default `http://localhost:5173`) |

See also: `DEPLOYMENT.md` (Vercel services + env vars) and `docs/email_verification.md`.
