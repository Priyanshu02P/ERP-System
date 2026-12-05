import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { useAuth } from '../state/AuthContext';
import { useToast } from '../state/ToastContext';
import Modal from '../components/Modal';
import { fmtDate } from '../utils/format';

const ALL_ROLES = [
  'ADMIN',
  'PURCHASE_MANAGER',
  'PURCHASE_OFFICER',
  'WAREHOUSE',
  'QC_INSPECTOR',
  'QC_SUPERVISOR',
  'MAINTENANCE_ENGINEER',
  'MAINTENANCE_SUPERVISOR',
  'REQUESTER',
  'VISITOR',
];

const SAFE_API_KEY_PERMS = [
  'masterdata:read',
  'supplier:read',
  'warehouse:read',
  'inventory:read',
  'pr:read',
  'pr:create',
  'rfq:read',
  'quotation:read',
  'quotation:ingest',
  'po:read',
  'po:confirm',
  'qcai:read',
  'qcai:ingest',
  'invoice:read',
  'invoice:ingest',
  'machine:read',
  'maint:read',
  'insight:read',
  'insight:ingest',
  'dashboard:read',
  'sandbox:manage',
];

export default function AdminIAM() {
  const { hasPerm } = useAuth();
  const toast = useToast();

  const canUsers = hasPerm('user:manage');
  const canSessions = hasPerm('session:manage');
  const canKeys = hasPerm('apikey:manage');
  const canSandboxes = hasPerm('sandbox:manage');

  const defaultTab = canUsers ? 'users' : canSessions ? 'sessions' : canKeys ? 'keys' : 'sandboxes';
  const [tab, setTab] = useState(defaultTab);

  const [users, setUsers] = useState([]);
  const [sessions, setSessions] = useState([]);
  const [keys, setKeys] = useState([]);
  const [sandboxes, setSandboxes] = useState([]);

  const [createUserOpen, setCreateUserOpen] = useState(false);
  const [createKeyOpen, setCreateKeyOpen] = useState(false);
  const [oneTimeSecret, setOneTimeSecret] = useState(null);

  const loadAll = useCallback(async () => {
    try {
      const [u, s, k, sb] = await Promise.all([
        canUsers ? api('/admin/users') : Promise.resolve([]),
        canSessions ? api('/admin/sessions') : Promise.resolve([]),
        canKeys ? api('/admin/api-keys') : Promise.resolve([]),
        canSandboxes ? api('/admin/sandboxes') : Promise.resolve([]),
      ]);
      setUsers(u);
      setSessions(s);
      setKeys(k);
      setSandboxes(sb);
    } catch (err) {
      toast(err.message, 'error');
    }
  }, [canUsers, canSessions, canKeys, canSandboxes, toast]);

  useEffect(() => {
    loadAll();
  }, [loadAll]);

  const toggleUserActive = async (u) => {
    try {
      await api(`/admin/users/${u.id}/${u.is_active ? 'disable' : 'enable'}`, { method: 'POST' });
      toast(`User ${u.username} ${u.is_active ? 'disabled' : 'enabled'}.`);
      loadAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const unlockUser = async (u) => {
    try {
      await api(`/admin/users/${u.id}/unlock`, { method: 'POST' });
      toast(`Unlocked ${u.username}.`);
      loadAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const resetPassword = async (u) => {
    if (!window.confirm(`Reset password for ${u.username}? All active sessions will be revoked.`)) return;
    try {
      const res = await api(`/admin/users/${u.id}/reset-password`, { method: 'POST' });
      setOneTimeSecret({
        title: `Temporary password for ${res.username}`,
        value: res.temporary_password,
        note: 'Shown once. User must change it on next login.',
      });
      loadAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const revokeSession = async (id) => {
    try {
      await api(`/admin/sessions/${id}/revoke`, { method: 'POST' });
      toast('Session revoked.');
      loadAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const revokeKey = async (id) => {
    if (!window.confirm('Revoke this API key?')) return;
    try {
      await api(`/admin/api-keys/${id}/revoke`, { method: 'POST' });
      toast('API key revoked.');
      loadAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const sweepSandboxes = async () => {
    try {
      const res = await api('/admin/sandboxes/sweep', { method: 'POST' });
      toast(`Swept ${res.dropped_sandboxes} sandboxes and ${res.dropped_orphan_schemas} orphan schemas.`);
      loadAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const purgeSandbox = async (id) => {
    if (!window.confirm('Drop this visitor sandbox now?')) return;
    try {
      await api(`/admin/sandboxes/${id}`, { method: 'DELETE' });
      toast('Sandbox dropped.');
      loadAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  return (
    <section className="page active">
      <div className="page-header">
        <div>
          <h1>Access &amp; Security Admin</h1>
          <p>Manage users, role assignments, active sessions, service API keys, and visitor sandboxes.</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={loadAll}>⟳ Refresh</button>
          {canUsers && tab === 'users' && (
            <button className="btn btn-primary" onClick={() => setCreateUserOpen(true)}>+ Create user</button>
          )}
          {canKeys && tab === 'keys' && (
            <button className="btn btn-primary" onClick={() => setCreateKeyOpen(true)}>+ Issue API key</button>
          )}
          {canSandboxes && tab === 'sandboxes' && (
            <button className="btn btn-primary" onClick={sweepSandboxes}>Sweep expired</button>
          )}
        </div>
      </div>

      <div className="toolbar" style={{ gap: '0.5rem' }}>
        {canUsers && <button className={`btn btn-sm ${tab === 'users' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('users')}>Users ({users.length})</button>}
        {canSessions && <button className={`btn btn-sm ${tab === 'sessions' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('sessions')}>Sessions ({sessions.length})</button>}
        {canKeys && <button className={`btn btn-sm ${tab === 'keys' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('keys')}>API Keys ({keys.length})</button>}
        {canSandboxes && <button className={`btn btn-sm ${tab === 'sandboxes' ? 'btn-primary' : 'btn-secondary'}`} onClick={() => setTab('sandboxes')}>Sandboxes ({sandboxes.length})</button>}
      </div>

      {tab === 'users' && canUsers && (
        <div className="table-container">
          <table>
            <thead>
              <tr><th>Username</th><th>Display name</th><th>Roles</th><th>Status</th><th>Expires</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {users.map(u => (
                <tr key={u.id}>
                  <td className="mono">{u.username}</td>
                  <td>{u.display_name}</td>
                  <td>{u.roles.map(r => <span key={r} className="role-pill">{r}</span>)}</td>
                  <td>
                    {u.is_active ? (u.locked_until ? 'LOCKED' : 'Active') : 'Disabled'}
                    {u.must_change_password ? ' (pw change)' : ''}
                  </td>
                  <td className="mono">{u.account_expires_at ? fmtDate(u.account_expires_at) : '—'}</td>
                  <td>
                    <div className="cell-actions">
                      <button className="btn btn-ghost btn-sm" onClick={() => resetPassword(u)}>Reset pw</button>
                      {u.locked_until && <button className="btn btn-ghost btn-sm" onClick={() => unlockUser(u)}>Unlock</button>}
                      <button className="btn btn-ghost btn-sm" onClick={() => toggleUserActive(u)}>
                        {u.is_active ? 'Disable' : 'Enable'}
                      </button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'sessions' && canSessions && (
        <div className="table-container">
          <table>
            <thead>
              <tr><th>ID</th><th>User</th><th>IP</th><th>Last seen</th><th>Expires</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {sessions.map(s => (
                <tr key={s.id}>
                  <td className="mono">#{s.id}</td>
                  <td className="mono">{s.username || '#' + s.user_id}</td>
                  <td className="mono">{s.ip_address || '—'}</td>
                  <td className="mono">{new Date(s.last_seen_at).toLocaleString()}</td>
                  <td className="mono">{new Date(s.expires_at).toLocaleString()}</td>
                  <td>
                    <button className="btn btn-danger btn-sm" onClick={() => revokeSession(s.id)}>Revoke</button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'keys' && canKeys && (
        <div className="table-container">
          <table>
            <thead>
              <tr><th>Name</th><th>Prefix</th><th>Permissions</th><th>Last used</th><th>Status</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {keys.map(k => (
                <tr key={k.id}>
                  <td>{k.name}</td>
                  <td className="mono">{k.key_prefix}…</td>
                  <td className="mono" style={{ fontSize: '0.74rem' }}>{(k.permissions || []).join(', ')}</td>
                  <td className="mono">{k.last_used_at ? new Date(k.last_used_at).toLocaleString() : 'Never'}</td>
                  <td>{k.revoked_at ? 'Revoked' : 'Active'}</td>
                  <td>
                    {!k.revoked_at && (
                      <button className="btn btn-danger btn-sm" onClick={() => revokeKey(k.id)}>Revoke</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {tab === 'sandboxes' && canSandboxes && (
        <div className="table-container">
          <table>
            <thead>
              <tr><th>ID</th><th>User</th><th>Schema</th><th>Source</th><th>Status</th><th>Idle expires</th><th>Hard cap</th><th>Actions</th></tr>
            </thead>
            <tbody>
              {sandboxes.map(sb => (
                <tr key={sb.id}>
                  <td className="mono">#{sb.id}</td>
                  <td className="mono">{sb.username || '#' + sb.user_id}</td>
                  <td className="mono">{sb.schema_name}</td>
                  <td>{sb.source}</td>
                  <td>{sb.status}</td>
                  <td className="mono">{new Date(sb.idle_expires_at).toLocaleTimeString()}</td>
                  <td className="mono">{new Date(sb.expires_at).toLocaleTimeString()}</td>
                  <td>
                    {sb.status === 'ACTIVE' && (
                      <button className="btn btn-danger btn-sm" onClick={() => purgeSandbox(sb.id)}>Drop</button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {createUserOpen && (
        <CreateUserModal
          onClose={() => setCreateUserOpen(false)}
          onSubmit={async (body) => {
            await api('/admin/users', { method: 'POST', body: JSON.stringify(body) });
            setCreateUserOpen(false);
            toast('User created.');
            loadAll();
          }}
        />
      )}

      {createKeyOpen && (
        <CreateKeyModal
          onClose={() => setCreateKeyOpen(false)}
          onSubmit={async (body) => {
            const res = await api('/admin/api-keys', { method: 'POST', body: JSON.stringify(body) });
            setCreateKeyOpen(false);
            setOneTimeSecret({
              title: `API key '${res.name}'`,
              value: res.raw_key,
              note: 'Copy this key now — it will never be shown again.',
            });
            loadAll();
          }}
        />
      )}

      {oneTimeSecret && (
        <Modal open onClose={() => setOneTimeSecret(null)} title={oneTimeSecret.title}>
          <p style={{ color: 'var(--text-muted)', fontSize: '0.86rem', marginBottom: '0.75rem' }}>{oneTimeSecret.note}</p>
          <div className="secret-box mono">{oneTimeSecret.value}</div>
          <div className="modal-footer">
            <button type="button" className="btn btn-primary" onClick={() => setOneTimeSecret(null)}>Done</button>
          </div>
        </Modal>
      )}
    </section>
  );
}

function CreateUserModal({ onClose, onSubmit }) {
  const toast = useToast();
  const [username, setUsername] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [roles, setRoles] = useState(['REQUESTER']);
  const [mustChange, setMustChange] = useState(true);
  const [visitorDays, setVisitorDays] = useState('7');

  const toggleRole = (r) => {
    if (r === 'VISITOR') {
      setRoles(['VISITOR']);
      return;
    }
    setRoles(prev => {
      const withoutVisitor = prev.filter(x => x !== 'VISITOR');
      return withoutVisitor.includes(r) ? withoutVisitor.filter(x => x !== r) : [...withoutVisitor, r];
    });
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!roles.length) { toast('Select at least one role.', 'error'); return; }
    const payload = {
      username,
      display_name: displayName || username,
      password,
      roles,
      must_change_password: mustChange,
    };
    if (roles.includes('VISITOR')) {
      const days = Math.min(30, Math.max(1, Number(visitorDays) || 7));
      payload.account_expires_at = new Date(Date.now() + days * 86400_000).toISOString();
    }
    try {
      await onSubmit(payload);
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  return (
    <Modal open onClose={onClose} title="Create user" wide>
      <form onSubmit={handleSubmit}>
        <div className="form-row-2">
          <div className="form-group"><label>Username</label><input type="text" required value={username} onChange={(e) => setUsername(e.target.value)} placeholder="lowercase a-z0-9._-" /></div>
          <div className="form-group"><label>Display name</label><input type="text" required value={displayName} onChange={(e) => setDisplayName(e.target.value)} placeholder="Full name" /></div>
        </div>
        <div className="form-group">
          <label>Initial password (min 12 chars)</label>
          <input type="password" required minLength={12} maxLength={128} value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        <div className="form-group">
          <label>Roles (VISITOR is exclusive)</label>
          <div className="checkbox-grid">
            {ALL_ROLES.map(r => (
              <label key={r} className="checkbox-chip">
                <input type="checkbox" checked={roles.includes(r)} onChange={() => toggleRole(r)} />
                <span>{r}</span>
              </label>
            ))}
          </div>
        </div>
        {roles.includes('VISITOR') && (
          <div className="form-group">
            <label>Visitor account lifetime (days, max 30)</label>
            <input type="number" min={1} max={30} value={visitorDays} onChange={(e) => setVisitorDays(e.target.value)} />
          </div>
        )}
        <label className="checkbox-chip" style={{ marginBottom: '0.75rem' }}>
          <input type="checkbox" checked={mustChange} onChange={(e) => setMustChange(e.target.checked)} />
          <span>Require password change on first login</span>
        </label>
        <div className="modal-footer">
          <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary">Create user</button>
        </div>
      </form>
    </Modal>
  );
}

function CreateKeyModal({ onClose, onSubmit }) {
  const toast = useToast();
  const [name, setName] = useState('');
  const [perms, setPerms] = useState(['quotation:ingest']);

  const togglePerm = (p) => {
    setPerms(prev => (prev.includes(p) ? prev.filter(x => x !== p) : [...prev, p]));
  };

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!perms.length) { toast('Select at least one permission.', 'error'); return; }
    try {
      await onSubmit({ name, permissions: perms });
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  return (
    <Modal open onClose={onClose} title="Issue service API key" wide>
      <form onSubmit={handleSubmit}>
        <div className="form-group">
          <label>Key name (e.g. n8n-quotation-ocr)</label>
          <input type="text" required value={name} onChange={(e) => setName(e.target.value)} />
        </div>
        <div className="form-group">
          <label>Scoped permissions</label>
          <div className="checkbox-grid">
            {SAFE_API_KEY_PERMS.map(p => (
              <label key={p} className="checkbox-chip">
                <input type="checkbox" checked={perms.includes(p)} onChange={() => togglePerm(p)} />
                <span className="mono" style={{ fontSize: '0.76rem' }}>{p}</span>
              </label>
            ))}
          </div>
        </div>
        <div className="modal-footer">
          <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary">Issue key</button>
        </div>
      </form>
    </Modal>
  );
}
