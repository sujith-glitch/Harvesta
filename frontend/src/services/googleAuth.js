import { resolveApiBase } from '../utils/chatRequest';

const API_BASE_URL = resolveApiBase(
  import.meta.env.VITE_API_BASE_URL,
  typeof window !== 'undefined' ? window.location : undefined,
  import.meta.env.DEV,
);

/**
 * Ask the backend whether "Continue with Google" is configured
 * (GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET are set). Never throws.
 */
export async function googleStatus() {
  try {
    const response = await fetch(`${API_BASE_URL}/api/auth/google/status`, {
      method: 'GET',
      headers: { 'Accept': 'application/json' },
    });
    if (!response.ok) return { configured: false };
    const data = await response.json();
    return { configured: Boolean(data?.configured) };
  } catch {
    return { configured: false };
  }
}

/**
 * Backend URL that starts the Google OAuth flow. The browser is sent here
 * with a redirect back to THIS origin's /auth/google/callback page.
 */
export function googleLoginUrl() {
  const callbackPage = `${window.location.origin}/auth/google/callback`;
  return `${API_BASE_URL}/api/auth/google/login?redirect_uri=${encodeURIComponent(callbackPage)}`;
}
