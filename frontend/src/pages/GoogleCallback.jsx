import { useEffect, useRef, useState } from 'react';
import PropTypes from 'prop-types';
import { Leaf, Loader2, CheckCircle2, AlertTriangle, ArrowRight } from 'lucide-react';
import { setAuthToken, getMe } from '../services/api';

/**
 * Google OAuth landing page.
 * The backend redirects here as: /auth/google/callback?token=...&email=...&name=...&session_id=...
 * (or ?error=... when something went wrong).
 */
export function GoogleCallback({ onAuthenticated, onSwitchToLogin }) {
  const [phase, setPhase] = useState('loading'); // loading | success | error
  const [errorMessage, setErrorMessage] = useState('');
  const [userName, setUserName] = useState('');
  const handled = useRef(false);

  useEffect(() => {
    if (handled.current) return;
    handled.current = true;

    const params = new URLSearchParams(window.location.search);
    const token = params.get('token');
    const sessionId = params.get('session_id');
    const error = params.get('error');

    // Clean the browser URL so refreshes don't replay the token
    window.history.replaceState({}, document.title, '/');

    if (error) {
      setErrorMessage(error);
      setPhase('error');
      return;
    }

    if (!token) {
      setErrorMessage('Google sign-in did not return a session token. Please try again.');
      setPhase('error');
      return;
    }

    setAuthToken(token);
    // Keep server-side session telemetry (heartbeats) working after
    // Google login, mirroring what the password login flow stores.
    if (sessionId) localStorage.setItem('smart_agri_session_id', sessionId);

    (async () => {
      try {
        const userData = await getMe();
        setUserName(userData?.full_name || params.get('name') || 'Farmer');
        setPhase('success');
        // Enter the dashboard after a short confirmation beat
        setTimeout(() => onAuthenticated(userData), 900);
      } catch (err) {
        setErrorMessage(err.message || 'Could not start your session. Please try again.');
        setPhase('error');
      }
    })();
  }, [onAuthenticated]);

  return (
    <div className="auth-shell">
      <div className="auth-card-h">
        <div style={{ textAlign: 'center', marginBottom: 18 }}>
          <div className="brand-ring" style={{ margin: '0 auto 16px' }}>
            <Leaf size={30} strokeWidth={2.2} />
          </div>
          <span className="eyebrow-text">Harvesta · Smart Agriculture AI</span>
          <h2 style={{ fontSize: 24, fontWeight: 700, marginTop: 6 }}>Google Sign-In</h2>
        </div>

        {phase === 'loading' && (
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 10, padding: '26px 0', color: 'var(--c-ink-500)', fontSize: 14 }}>
            <Loader2 size={18} className="animate-spin" />
            Completing Google sign-in…
          </div>
        )}

        {phase === 'success' && (
          <div className="alert-h success">
            <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            <p>
              Welcome, <strong className="strong-600">{userName}</strong>! Your Google account
              is verified. Taking you to your dashboard…
            </p>
          </div>
        )}

        {phase === 'error' && (
          <>
            <div className="alert-h error" role="alert">
              <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
              {errorMessage}
            </div>
            <button
              type="button"
              className="btn-pill"
              onClick={onSwitchToLogin}
              style={{ width: '100%', justifyContent: 'center', marginTop: 18 }}
            >
              Back to Farmer Login <ArrowRight size={14} />
            </button>
          </>
        )}
      </div>
    </div>
  );
}

GoogleCallback.propTypes = {
  onAuthenticated: PropTypes.func.isRequired,
  onSwitchToLogin: PropTypes.func.isRequired,
};

export default GoogleCallback;
