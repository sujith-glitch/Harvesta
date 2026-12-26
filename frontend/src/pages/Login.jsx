import { useState, useEffect } from 'react';
import PropTypes from 'prop-types';
import { Leaf, Mail, Lock, Eye, EyeOff, LogIn, AlertTriangle, Loader2, ArrowRight, Sparkles } from 'lucide-react';
import { googleStatus, googleLoginUrl } from '../services/googleAuth';

const GoogleIcon = () => (
  <svg width="18" height="18" viewBox="0 0 48 48" aria-hidden="true">
    <path fill="#FFC107" d="M43.611 20.083H42V20H24v8h11.303c-1.649 4.657-6.08 8-11.303 8-6.627 0-12-5.373-12-12s5.373-12 12-12c3.051 0 5.71 1.23 7.729 3.193l5.573-5.573C36.668 6.193 30.622 4 24 4 12.955 4 4 12.955 4 24s8.955 20 20 20c11.045 0 19-8.955 19-20 0-1.341-.138-2.6-.409-3.817z" />
    <path fill="#FF3D00" d="M6.306 14.691l6.571 4.829C14.655 15.108 18.961 12 24 12c3.051 0 5.71 1.23 7.729 3.193l5.573-5.573C36.668 6.193 30.622 4 24 4 16.318 4 9.656 8.337 6.306 14.691z" />
    <path fill="#4CAF50" d="M24 44c5.166 0 9.86-1.977 13.409-5.135l-6.206-5.243C29.212 35.571 26.716 36.5 24 36.5c-5.198 0-9.626-3.336-11.207-7.933l-6.57 5.091C9.656 39.663 16.318 44 24 44z" />
    <path fill="#1976D2" d="M43.611 20.083H42V20H24v8h11.303c-.792 2.237-2.239 4.166-4.097 5.622l6.206 5.243C41.086 35.516 44 30.489 44 24c0-1.341-.138-2.6-.409-3.817z" />
  </svg>
);

export function Login({ onLogin, onSwitchToSignup, onSwitchToForgotPassword }) {
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [rememberMe, setRememberMe] = useState(false);
  const [error, setError] = useState('');
  const [isUnverified, setIsUnverified] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [isDemoLoading, setIsDemoLoading] = useState(false);
  const [isGoogleReady, setIsGoogleReady] = useState(false);

  // Show the Google button only when the backend has it configured
  // (GOOGLE_CLIENT_ID + GOOGLE_CLIENT_SECRET set on the API server).
  useEffect(() => {
    let mounted = true;
    googleStatus().then((res) => {
      if (mounted && res && res.configured) setIsGoogleReady(true);
    });
    return () => { mounted = false; };
  }, []);

  const handleGoogleLogin = () => {
    if (!isGoogleReady) {
      setError(
        'Google sign-in is not configured on this server yet. The admin must set GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET (see DEPLOYMENT.md / docs/LOGIN_SETUP_GUIDE.md) — after that, this button logs you in with the Google account already signed in to this browser.'
      );
      return;
    }
    setError('');
    window.location.href = googleLoginUrl();
  };

  const handleDemoLogin = async () => {
    setIsDemoLoading(true);
    setError('');
    try {
      await onLogin({ email: 'demo', password: 'demo' });
    } catch (err) {
      setError(err.message || 'Demo login failed.');
      setIsDemoLoading(false);
    }
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!email || !password) {
      setError('Please enter both email and password.');
      return;
    }
    setError('');
    setIsUnverified(false);
    setIsLoading(true);
    try {
      await onLogin({ email, password });
    } catch (err) {
      const errorMessage = err.message || '';
      const normalizedMessage = errorMessage.toLowerCase();
      if (normalizedMessage.includes('create your password') || normalizedMessage.includes('original device')) {
        setError(errorMessage);
      } else if (err.status === 403 && normalizedMessage.includes('not verified')) {
        setIsUnverified(true);
        setError('Your email address is not verified. Continue registration and enter the four-digit code from your email.');
      } else {
        setError(err.message || 'Login failed. Please check your credentials.');
      }
    } finally {
      setIsLoading(false);
    }
  };

  return (
    <div className="auth-shell">
      <div className="auth-card-h">
        {/* Brand + heading */}
        <div style={{ textAlign: 'center', marginBottom: 28 }}>
          <div className="brand-ring" style={{ margin: '0 auto 16px' }}>
            <Leaf size={30} strokeWidth={2.4} />
          </div>
          <span className="eyebrow-text">Harvesta · Smart Agriculture AI</span>
          <h2 style={{ fontSize: 26, fontWeight: 700, marginTop: 6 }}>Farmer Login</h2>
          <p className="muted" style={{ fontSize: 13, marginTop: 4 }}>
            Sign in to access your AI Farm Assistant.
          </p>
        </div>

        {error && (
          <div className="alert-h error" role="alert">
            <AlertTriangle size={16} style={{ flexShrink: 0, marginTop: 2 }} />
            {error}
          </div>
        )}

        {isUnverified && (
          <div style={{ textAlign: 'center', marginTop: 12, marginBottom: 4 }}>
            <p className="muted" style={{ fontSize: 13, marginBottom: 12 }}>
              Open the registration screen with the same email to enter or resend your code.
            </p>
            <button type="button" className="btn-pill-outline" onClick={onSwitchToSignup}>
              <Mail size={14} /> Continue Email Verification
            </button>
          </div>
        )}

        <form onSubmit={handleSubmit} style={{ marginTop: 16 }}>
          {/* Email */}
          <div className="form-group-h" style={{ marginBottom: 14 }}>
            <label htmlFor="email" className="form-label-h">Farmer Email Address</label>
            <div style={{ position: 'relative' }}>
              <Mail size={15} style={{ position: 'absolute', left: 14, top: '50%', transform: 'translateY(-50%)', color: 'var(--c-ink-300)' }} />
              <input
                type="email"
                id="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="e.g. farmer@gmail.com"
                className="form-input-h"
                style={{ paddingLeft: 38 }}
                disabled={isLoading}
                required
              />
            </div>
          </div>

          {/* Password */}
          <div className="form-group-h" style={{ marginBottom: 12 }}>
            <label htmlFor="password" className="form-label-h">Password</label>
            <div style={{ position: 'relative' }}>
              <Lock size={15} style={{ position: 'absolute', left: 14, top: '50%', transform: 'translateY(-50%)', color: 'var(--c-ink-300)' }} />
              <input
                type={showPassword ? 'text' : 'password'}
                id="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                className="form-input-h"
                style={{ paddingLeft: 38, paddingRight: 38 }}
                disabled={isLoading}
                required
              />
              <button
                type="button"
                onClick={() => setShowPassword(!showPassword)}
                style={{
                  position: 'absolute',
                  right: 12,
                  top: '50%',
                  transform: 'translateY(-50%)',
                  background: 'none',
                  border: 'none',
                  color: 'var(--c-ink-400)',
                  cursor: 'pointer',
                  padding: 4,
                }}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
              >
                {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
              </button>
            </div>
          </div>

          <div className="flex items-center justify-between flex-wrap gap-2" style={{ marginBottom: 18 }}>
            <label className="flex items-center gap-2 cursor-pointer" style={{ fontSize: 13, color: 'var(--c-ink-600)' }}>
              <input
                type="checkbox"
                checked={rememberMe}
                onChange={(e) => setRememberMe(e.target.checked)}
                disabled={isLoading}
                style={{ accentColor: 'var(--c-lime-deep)' }}
              />
              Remember me
            </label>
            <button type="button" className="btn-ghost" onClick={onSwitchToForgotPassword}>
              Forgot Password?
            </button>
          </div>

          <button type="submit" className="btn-pill w-full justify-center" disabled={isLoading || isDemoLoading} style={{ width: '100%', justifyContent: 'center' }}>
            {isLoading ? (
              <>
                <Loader2 size={16} className="animate-spin" /> Authenticating…
              </>
            ) : (
              <>
                <LogIn size={16} strokeWidth={2.4} /> Sign In to Dashboard <ArrowRight size={14} />
              </>
            )}
          </button>

          {/* Continue with Google — always visible. When the server has not
              configured OAuth yet, clicking it explains exactly what is missing
              instead of hiding the feature silently. */}
          <>
            <div style={{ display: 'flex', alignItems: 'center', gap: 10, marginTop: 18 }}>
              <span className="divider-h" style={{ flex: 1, margin: 0 }} />
              <span className="muted" style={{ fontSize: 11.5 }}>or</span>
              <span className="divider-h" style={{ flex: 1, margin: 0 }} />
            </div>
            <button
              type="button"
              onClick={handleGoogleLogin}
              disabled={isLoading || isDemoLoading}
              style={{
                width: '100%',
                marginTop: 14,
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                gap: 10,
                padding: '11px 16px',
                borderRadius: 999,
                border: '1.5px solid rgba(15, 23, 42, 0.14)',
                background: '#FFFFFF',
                color: 'var(--c-ink-900)',
                fontWeight: 600,
                fontSize: 13.5,
                cursor: 'pointer',
                boxShadow: '0 1px 2px rgba(15, 23, 42, 0.05)',
                transition: 'all 0.18s ease',
              }}
            >
              <GoogleIcon /> Continue with Google
            </button>
            <p className="muted" style={{ textAlign: 'center', fontSize: 11.5, marginTop: 8 }}>
              {isGoogleReady
                ? 'Uses the Google account already signed in to this browser — no password needed.'
                : 'Requires one-time GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET setup on the server.'}
            </p>
          </>

          {/* Demo Login — only available when VITE_ENABLE_DEMO_MODE=true */}
          {import.meta.env.VITE_ENABLE_DEMO_MODE === 'true' && (
            <>
              <button
                type="button"
                onClick={handleDemoLogin}
                disabled={isLoading || isDemoLoading}
                style={{
                  width: '100%',
                  marginTop: 10,
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  gap: 8,
                  padding: '11px 16px',
                  borderRadius: 999,
                  border: '1.5px dashed var(--c-lime-deep)',
                  background: 'rgba(212, 225, 87, 0.18)',
                  color: 'var(--c-ink-900)',
                  fontWeight: 600,
                  fontSize: 13,
                  cursor: isLoading || isDemoLoading ? 'not-allowed' : 'pointer',
                  opacity: isLoading || isDemoLoading ? 0.6 : 1,
                  transition: 'all 0.18s ease',
                }}
              >
                {isDemoLoading ? (
                  <>
                    <Loader2 size={15} className="animate-spin" /> Loading demo workspace…
                  </>
                ) : (
                  <>
                    <Sparkles size={15} strokeWidth={2.4} /> Test Login (Demo Mode)
                  </>
                )}
              </button>
              <p className="muted" style={{ textAlign: 'center', fontSize: 11.5, marginTop: 8 }}>
                Demo environment enabled via VITE_ENABLE_DEMO_MODE.
              </p>
            </>
          )}
        </form>

        <div className="divider-h" />

        <p className="muted" style={{ textAlign: 'center', fontSize: 13 }}>
          New to Smart Agriculture AI?{' '}
          <button type="button" className="btn-ghost" onClick={onSwitchToSignup} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
            Create Farmer Account <ArrowRight size={12} />
          </button>
        </p>

        <p style={{ textAlign: 'center', fontSize: 10.5, marginTop: 14, letterSpacing: '0.04em', opacity: 0.62 }}>
          HARVESTA UI · v2.1 · OFFICIAL BUILD
        </p>
      </div>
    </div>
  );
}

Login.propTypes = {
  onLogin: PropTypes.func.isRequired,
  onSwitchToSignup: PropTypes.func.isRequired,
  onSwitchToForgotPassword: PropTypes.func.isRequired,
};

export default Login;
