import { useEffect, useRef, useState } from 'react';
import { useAppData } from '../state/AppDataContext';
import { useAuth } from '../state/AuthContext';
import { useToast } from '../state/ToastContext';
import { fmtDate } from '../utils/format';

const ACTIONS = [
  'RECEIVE', 'ISSUE', 'MOVE', 'RESERVE', 'RELEASE', 'STATUS_CHANGE', 'ADJUST', 'DELETE', 'SEED',
  'PR_CREATE', 'PR_SUBMIT', 'PR_APPROVE', 'PR_REJECT',
  'RFQ_CREATE', 'RFQ_SEND', 'RFQ_CLOSE',
  'QUOTATION_CREATE', 'QUOTATION_INGEST', 'QUOTATION_REVIEW', 'QUOTATION_SELECT', 'QUOTATION_REJECT',
  'PO_CREATE', 'PO_SEND', 'PO_CONFIRM', 'PO_CANCEL',
  'GRN_CREATE', 'GRN_CLOSE', 'QC_INSPECT', 'QC_DEVIATION_APPROVE',
  'INVOICE_CREATE', 'INVOICE_INGEST', 'INVOICE_MATCH', 'INVOICE_APPROVE_PAYMENT', 'INVOICE_MARK_PAID',
  'LOGIN_SUCCESS', 'LOGIN_FAILURE', 'PERMISSION_DENIED', 'SOD_VIOLATION', 'SOD_WARNING', 'IDENTITY_OVERRIDE_IGNORED',
];

export default function Logs() {
  const { logs, loadLogs } = useAppData();
  const { hasPerm } = useAuth();
  const toast = useToast();
  const [search, setSearch] = useState('');
  const [action, setAction] = useState('');
  const [category, setCategory] = useState('');
  const [includeSandbox, setIncludeSandbox] = useState(false);
  const debounceRef = useRef(null);

  const canSecurity = hasPerm('user:manage');
  const canSandbox = hasPerm('sandbox:manage');

  const refresh = async (a, s, c, sb) => {
    try {
      await loadLogs({ action: a, search: s, category: c, includeSandbox: sb });
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  useEffect(() => {
    clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => refresh(action, search, category, includeSandbox), 150);
    return () => clearTimeout(debounceRef.current);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [search, action, category, includeSandbox]);

  return (
    <section className="page active">
      <div className="page-header">
        <div>
          <h1>Activity logs</h1>
          <p>Structured audit trail from <code className="mono">iam.audit_log</code> with verified actor identity.</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => refresh(action, search, category, includeSandbox)}>⟳ Refresh</button>
        </div>
      </div>

      <div className="toolbar">
        <div className="search-wrap">
          <span className="search-icon">⌕</span>
          <input type="text" placeholder="Search log details…" value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <select value={action} onChange={(e) => setAction(e.target.value)}>
          <option value="">All actions</option>
          {ACTIONS.map(a => <option key={a} value={a}>{a}</option>)}
        </select>
        {canSecurity && (
          <select value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">All categories</option>
            <option value="BUSINESS">BUSINESS</option>
            <option value="SECURITY">SECURITY</option>
          </select>
        )}
        {canSandbox && (
          <label className="checkbox-chip">
            <input type="checkbox" checked={includeSandbox} onChange={(e) => setIncludeSandbox(e.target.checked)} />
            <span>Include sandbox</span>
          </label>
        )}
        <div className="toolbar-spacer"></div>
        <span className="result-count">{logs.length} entries</span>
      </div>

      <div className="table-container">
        <table>
          <thead>
            <tr><th>Timestamp</th><th>Actor</th><th>Category</th><th>Action</th><th>Entity</th><th>ID</th><th>Details</th></tr>
          </thead>
          <tbody>
            {logs.length === 0 ? (
              <tr><td colSpan={7}>
                <div className="empty-state">
                  <div className="empty-icon">☰</div><p>No log entries yet.</p>
                  <div className="empty-sub">Actions like receiving or dispatching stock will appear here.</div>
                </div>
              </td></tr>
            ) : logs.map((l, i) => (
              <tr key={l.id || i}>
                <td className="mono">{fmtDate(l.timestamp)} <span style={{ color: 'var(--text-faint)' }}>{new Date(l.timestamp).toLocaleTimeString()}</span></td>
                <td className="mono">{l.actor || 'system'}</td>
                <td className="mono" style={{ fontSize: '0.74rem' }}>{l.category || 'BUSINESS'}</td>
                <td><span className={`action-badge act-${l.action}`}>{l.action}</span></td>
                <td>{l.entity}</td>
                <td className="mono">{l.entity_id ?? '—'}</td>
                <td className="mono" style={{ fontSize: '0.74rem', color: 'var(--text-muted)' }}>{JSON.stringify(l.details)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
