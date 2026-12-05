import { useMemo, useState } from 'react';
import { api } from '../api';
import { useAppData } from '../state/AppDataContext';
import { useAuth } from '../state/AuthContext';
import { useToast } from '../state/ToastContext';
import { fmtDate, fmtNum } from '../utils/format';
import { ConfidenceChip, DemoDataRibbon, TierBadge } from '../components/ModelInsightsUI';
import { PBadge } from '../components/Badges';
import Modal from '../components/Modal';

export default function MaintenanceAlerts({ onNavigate }) {
  const { maintenanceAlerts, loadMaintenanceAlerts, loadWorkOrders, loadMachines, loadMaintKPIs, loadLogs } = useAppData();
  const { hasPerm } = useAuth();
  const toast = useToast();

  const [statusFilter, setStatusFilter] = useState('');
  const [tierFilter, setTierFilter] = useState('');
  const [dismissTarget, setDismissTarget] = useState(null);
  const [dismissReason, setDismissReason] = useState('');

  const canAck = hasPerm('maint:ack');
  const canDismiss = hasPerm('maint:dismiss');
  const canWo = hasPerm('maint:wo_write');

  const rows = useMemo(() => {
    return (maintenanceAlerts || []).filter((a) => {
      if (statusFilter && a.status !== statusFilter) return false;
      if (tierFilter && a.tier !== tierFilter) return false;
      return true;
    });
  }, [maintenanceAlerts, statusFilter, tierFilter]);

  const refreshAll = () => Promise.all([
    loadMaintenanceAlerts(),
    loadWorkOrders(),
    loadMachines(),
    loadMaintKPIs(),
    loadLogs(),
  ]);

  const ackAlert = async (id) => {
    try {
      await api(`/maintenance-alerts/${id}/ack`, { method: 'POST' });
      toast('Alert acknowledged.');
      await refreshAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const submitDismiss = async (e) => {
    e.preventDefault();
    if (!dismissTarget) return;
    try {
      await api(`/maintenance-alerts/${dismissTarget.id}/dismiss`, {
        method: 'POST',
        body: JSON.stringify({ reason: dismissReason }),
      });
      toast(dismissTarget.tier === 'CRITICAL' ? 'Dismissal proposed for supervisor approval.' : 'Alert dismissed.');
      setDismissTarget(null);
      setDismissReason('');
      await refreshAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const approveDismissal = async (id) => {
    try {
      await api(`/maintenance-alerts/${id}/approve-dismissal`, { method: 'POST' });
      toast('CRITICAL alert dismissal approved.');
      await refreshAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const createWoFromAlert = async (a) => {
    try {
      await api('/maintenance-work-orders', {
        method: 'POST',
        body: JSON.stringify({
          machine_id: a.machine_id,
          alert_id: a.id,
          notes: `Created from ${a.ma_number} (${a.tier})`,
        }),
      });
      toast('Work order planned.');
      await refreshAll();
      onNavigate('maint-work-orders');
    } catch (err) { toast(err.message, 'error'); }
  };

  return (
    <section className="page active">
      <div className="page-header">
        <div>
          <h1>Maintenance alerts</h1>
          <p>Threshold-triggered machine alerts with confidence verification and CRITICAL SoD dismissal gate.</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => loadMaintenanceAlerts()}>⟳ Refresh</button>
        </div>
      </div>

      <DemoDataRibbon
        isSimulated
        modelStatus="results"
        text="Benchmark data (NASA C-MAPSS). Low-confidence alerts flag needs_verification and never auto-escalate to CRITICAL."
        modelId="pm-rul"
        onOpenDocs={onNavigate}
      />

      <div className="toolbar">
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All statuses</option>
          <option value="OPEN">Open</option>
          <option value="ACKNOWLEDGED">Acknowledged</option>
          <option value="WO_CREATED">WO Created</option>
          <option value="DISMISSAL_PROPOSED">Dismissal Proposed</option>
          <option value="DISMISSED">Dismissed</option>
          <option value="RESOLVED">Resolved</option>
        </select>
        <select value={tierFilter} onChange={(e) => setTierFilter(e.target.value)}>
          <option value="">All tiers</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="HIGH">HIGH</option>
          <option value="MODERATE">MODERATE</option>
        </select>
        <div className="toolbar-spacer" />
        <span className="result-count">{rows.length} alerts</span>
      </div>

      <div className="table-container">
        <table>
          <thead>
            <tr>
              <th>Alert #</th>
              <th>Machine</th>
              <th>Tier</th>
              <th>Confidence</th>
              <th>RUL / P(fail 30)</th>
              <th>Status</th>
              <th>Updated</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td colSpan={8}><div className="empty-state"><p>No maintenance alerts matching filter.</p></div></td></tr>
            ) : rows.map((a) => (
              <tr key={a.id}>
                <td className="mono">{a.ma_number}</td>
                <td>
                  <strong>{a.machine_code}</strong>
                  <div className="hint-text">{a.machine_name}</div>
                </td>
                <td>
                  <TierBadge tier={a.tier} />
                  {a.needs_verification && (
                    <div style={{ marginTop: '0.25rem' }}>
                      <span className="pbadge pbadge-progress">Needs verification</span>
                    </div>
                  )}
                </td>
                <td><ConfidenceChip confidence={a.confidence} /></td>
                <td className="mono">
                  {a.rul_pred != null ? `${fmtNum(a.rul_pred)} ± ${fmtNum(a.rul_spread)}` : '—'}
                  <div className="hint-text">{a.p_fail_30 != null ? `${(a.p_fail_30 * 100).toFixed(1)}%` : ''}</div>
                </td>
                <td><PBadge status={a.status} /></td>
                <td className="mono">{fmtDate(a.updated_at)}</td>
                <td>
                  <div className="cell-actions">
                    {canAck && a.status === 'OPEN' && (
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => ackAlert(a.id)}>Ack</button>
                    )}
                    {canWo && ['OPEN', 'ACKNOWLEDGED'].includes(a.status) && (
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => createWoFromAlert(a)}>Plan WO</button>
                    )}
                    {canAck && !['RESOLVED', 'DISMISSED', 'DISMISSAL_PROPOSED'].includes(a.status) && (
                      <button type="button" className="btn btn-ghost btn-sm" onClick={() => { setDismissTarget(a); setDismissReason(''); }}>
                        Dismiss
                      </button>
                    )}
                    {canDismiss && a.status === 'DISMISSAL_PROPOSED' && (
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => approveDismissal(a.id)}>
                        Approve dismissal
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {dismissTarget && (
        <Modal
          open
          onClose={() => setDismissTarget(null)}
          title={`${dismissTarget.tier === 'CRITICAL' ? 'Propose dismissal' : 'Dismiss alert'} — ${dismissTarget.ma_number}`}
        >
          <form onSubmit={submitDismiss}>
            {dismissTarget.tier === 'CRITICAL' && (
              <p className="hint-text" style={{ marginBottom: '0.8rem' }}>
                CRITICAL alerts require a different supervisor with <code>maint:dismiss</code> (SoD-7) to approve.
              </p>
            )}
            <div className="form-group">
              <label>Reason / engineer verification notes</label>
              <textarea
                required
                rows={3}
                value={dismissReason}
                onChange={(e) => setDismissReason(e.target.value)}
                placeholder="Explain why this alert is false-positive or deferred…"
              />
            </div>
            <div className="modal-footer">
              <button type="button" className="btn btn-secondary" onClick={() => setDismissTarget(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary">
                {dismissTarget.tier === 'CRITICAL' ? 'Propose dismissal' : 'Confirm dismiss'}
              </button>
            </div>
          </form>
        </Modal>
      )}
    </section>
  );
}
