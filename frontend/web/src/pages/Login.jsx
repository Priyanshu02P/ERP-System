import { useState } from 'react';
import { useAuth } from '../state/AuthContext';

export default function Login() {
  const { login } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setSubmitting(true);
    try {
      await login(username, password);
    } catch (err) {
      setError(err.message || 'Sign in failed');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="auth-shell">
      <div className="auth-card card">
        <div className="brand" style={{ marginBottom: '1.5rem' }}>
          <div className="brand-mark">IMS</div>
          <div className="brand-text">
            <span className="brand-title">Inventory Control</span>
            <span className="brand-sub">WAREHOUSE &amp; PROCUREMENT OPS</span>
          </div>
        </div>
        <h1 className="auth-title">Sign in</h1>
        <p className="auth-sub">Enter your account credentials to continue.</p>

        {error && <div className="auth-error">{error}</div>}

        <form onSubmit={handleSubmit}>
          <div className="form-group">
            <label>Username</label>
            <input
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="e.g. alice"
            />
          </div>
          <div className="form-group">
            <label>Password</label>
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="••••••••••••"
            />
          </div>
          <button type="submit" className="btn btn-primary" style={{ width: '100%', marginTop: '0.5rem' }} disabled={submitting}>
            {submitting ? 'Signing in…' : 'Sign in'}
          </button>
        </form>
      </div>
    </div>
  );
}

export function ForcePasswordChangeModal({ onClose, required = false }) {
  const { changePassword, logout } = useAuth();
  const [currentPw, setCurrentPw] = useState('');
  const [newPw, setNewPw] = useState('');
  const [confirmPw, setConfirmPw] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError('');
    if (newPw !== confirmPw) {
      setError('New passwords do not match.');
      return;
    }
    setBusy(true);
    try {
      await changePassword(currentPw, newPw);
      onClose?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="modal-backdrop open" onClick={required ? undefined : onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header">
          <h2>{required ? 'Password change required' : 'Change password'}</h2>
          {!required && <button className="modal-close" onClick={onClose}>✕</button>}
        </div>
        {required && (
          <p style={{ color: 'var(--text-muted)', fontSize: '0.86rem', marginBottom: '1rem' }}>
            Your account requires a password update before accessing the system (minimum 12 characters).
          </p>
        )}
        {error && <div className="auth-error">{error}</div>}
        <form onSubmit={submit}>
          <div className="form-group">
            <label>Current password</label>
            <input type="password" required value={currentPw} onChange={(e) => setCurrentPw(e.target.value)} />
          </div>
          <div className="form-group">
            <label>New password (12–128 chars)</label>
            <input type="password" required minLength={12} maxLength={128} value={newPw} onChange={(e) => setNewPw(e.target.value)} />
          </div>
          <div className="form-group">
            <label>Confirm new password</label>
            <input type="password" required minLength={12} maxLength={128} value={confirmPw} onChange={(e) => setConfirmPw(e.target.value)} />
          </div>
          <div className="modal-footer">
            {required ? (
              <button type="button" className="btn btn-secondary" onClick={logout}>Log out</button>
            ) : (
              <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
            )}
            <button type="submit" className="btn btn-primary" disabled={busy}>
              {busy ? 'Updating…' : 'Update password'}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
