import { useEffect, useState } from 'react';
import { useAuth } from '../state/AuthContext';
import { useAppData } from '../state/AppDataContext';
import { useToast } from '../state/ToastContext';
import Modal from './Modal';

function fmtTime(iso) {
  if (!iso) return '—';
  return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
}

function fmtCountdown(targetIso) {
  if (!targetIso) return '';
  const diff = Math.max(0, Math.floor((new Date(targetIso).getTime() - Date.now()) / 1000));
  const mins = Math.floor(diff / 60);
  const secs = diff % 60;
  return `${String(mins).padStart(2, '0')}:${String(secs).padStart(2, '0')}`;
}

export default function SandboxBanner() {
  const { user, hasRole, resetSandbox, startSandbox, logout, sandboxExpiredModal, setSandboxExpiredModal } = useAuth();
  const { init } = useAppData();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [, setTick] = useState(0);

  const isVisitor = hasRole('VISITOR');
  const sb = user?.sandbox;

  useEffect(() => {
    if (!isVisitor || !sb) return;
    const id = setInterval(() => setTick(t => t + 1), 1000);
    return () => clearInterval(id);
  }, [isVisitor, sb]);

  if (!isVisitor) return null;

  const effectiveExpiry = sb
    ? (new Date(sb.idle_expires_at) < new Date(sb.expires_at) ? sb.idle_expires_at : sb.expires_at)
    : null;

  const handleReset = async () => {
    if (!window.confirm('Reset sandbox? All temporary changes in your sandbox will be discarded.')) return;
    setBusy(true);
    try {
      await resetSandbox();
      await init();
      toast('Sandbox reset to fresh data.');
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  const handleStartNew = async () => {
    setBusy(true);
    try {
      await startSandbox();
      await init();
      toast('New sandbox started.');
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="sandbox-banner">
        <div className="sandbox-banner-text">
          <strong>Sandbox: changes are temporary</strong>
          {sb ? (
            <>
              {' '}and will be discarded at <span className="mono">{fmtTime(effectiveExpiry)}</span>
              {' '}(<span className="mono">{fmtCountdown(effectiveExpiry)}</span> remaining).
              {' '}Data as of <span className="mono">{fmtTime(sb.source_snapshot_at)}</span>.
            </>
          ) : (
            <> — your private disposable sandbox will start on your first action.</>
          )}
        </div>
        <div className="sandbox-banner-actions">
          <button className="btn btn-secondary btn-sm" disabled={busy} onClick={handleReset}>
            {busy ? 'Resetting…' : 'Reset sandbox'}
          </button>
        </div>
      </div>

      {sandboxExpiredModal && (
        <Modal open onClose={() => setSandboxExpiredModal(false)} title="Sandbox expired">
          <p style={{ color: 'var(--text-muted)', fontSize: '0.9rem', marginBottom: '1.25rem' }}>
            Your temporary visitor sandbox has expired and its data was discarded. Start a fresh sandbox to continue exploring.
          </p>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={logout}>Log out</button>
            <button type="button" className="btn btn-primary" disabled={busy} onClick={handleStartNew}>
              {busy ? 'Starting…' : 'Start new sandbox'}
            </button>
          </div>
        </Modal>
      )}
    </>
  );
}
