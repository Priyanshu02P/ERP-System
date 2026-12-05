import { useMemo, useState } from 'react';
import { api } from '../api';
import { useAppData } from '../state/AppDataContext';
import { useAuth } from '../state/AuthContext';
import { useToast } from '../state/ToastContext';
import { fmtDate, todayISO } from '../utils/format';
import { PBadge } from '../components/Badges';
import Modal from '../components/Modal';

export default function WorkOrders({ onNavigate }) {
  const {
    workOrders,
    machines,
    loadWorkOrders,
    loadMaintenanceAlerts,
    loadMachines,
    loadMaintKPIs,
    loadPRs,
    loadLogs,
  } = useAppData();
  const { hasPerm } = useAuth();
  const toast = useToast();

  const [statusFilter, setStatusFilter] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [machineId, setMachineId] = useState('');
  const [scheduledFor, setScheduledFor] = useState(todayISO());
  const [notes, setNotes] = useState('');

  const canWrite = hasPerm('maint:wo_write');
  const canCreatePr = hasPerm('pr:create');

  const rows = useMemo(() => {
    return (workOrders || []).filter((w) => !statusFilter || w.status === statusFilter);
  }, [workOrders, statusFilter]);

  const refreshAll = () => Promise.all([
    loadWorkOrders(),
    loadMaintenanceAlerts(),
    loadMachines(),
    loadMaintKPIs(),
    loadLogs(),
  ]);

  const createWo = async (e) => {
    e.preventDefault();
    try {
      await api('/maintenance-work-orders', {
        method: 'POST',
        body: JSON.stringify({
          machine_id: Number(machineId),
          scheduled_for: scheduledFor || undefined,
          notes: notes || undefined,
        }),
      });
      toast('Work order created.');
      setCreateOpen(false);
      setNotes('');
      await refreshAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const startWo = async (id) => {
    try {
      await api(`/maintenance-work-orders/${id}/start`, { method: 'POST' });
      toast('Work order started.');
      await refreshAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const completeWo = async (id) => {
    try {
      await api(`/maintenance-work-orders/${id}/complete`, { method: 'POST', body: JSON.stringify({}) });
      toast('Work order completed — alert resolved and machine health reset.');
      await refreshAll();
    } catch (err) { toast(err.message, 'error'); }
  };

  const orderSpareParts = async (id) => {
    try {
      const pr = await api(`/maintenance-work-orders/${id}/spare-parts-requisition`, { method: 'POST' });
      toast(`Draft PR ${pr.pr_number} created (net of available OK stock).`);
      await Promise.all([refreshAll(), loadPRs()]);
    } catch (err) { toast(err.message, 'error'); }
  };

  return (
    <section className="page active">
      <div className="page-header">
        <div>
          <h1>Maintenance work orders</h1>
          <p>Plan repairs, raise net-of-stock spare-part draft PRs, and complete service to reset machine health.</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => loadWorkOrders()}>⟳ Refresh</button>
          {canWrite && (
            <button className="btn btn-primary" onClick={() => setCreateOpen(true)}>+ New work order</button>
          )}
        </div>
      </div>

      <div className="toolbar">
        <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="">All statuses</option>
          <option value="PLANNED">Planned</option>
          <option value="IN_PROGRESS">In progress</option>
          <option value="COMPLETED">Completed</option>
        </select>
        <div className="toolbar-spacer" />
        <span className="result-count">{rows.length} work orders</span>
      </div>

      <div className="table-container">
        <table>
          <thead>
            <tr>
              <th>MWO #</th>
              <th>Machine</th>
              <th>Alert</th>
              <th>Scheduled</th>
              <th>Spare-parts PR</th>
              <th>Status</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td colSpan={7}><div className="empty-state"><p>No maintenance work orders yet.</p></div></td></tr>
            ) : rows.map((w) => (
              <tr key={w.id}>
                <td className="mono">{w.mwo_number}</td>
                <td><strong>{w.machine_code}</strong> <span className="hint-text">{w.machine_name}</span></td>
                <td className="mono">{w.alert_ma_number || '—'}</td>
                <td className="mono">{fmtDate(w.scheduled_for)}</td>
                <td className="mono">
                  {w.parts_pr_number ? (
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => onNavigate('requisitions')}>
                      {w.parts_pr_number} →
                    </button>
                  ) : '—'}
                </td>
                <td><PBadge status={w.status} /></td>
                <td>
                  <div className="cell-actions">
                    {canWrite && w.status === 'PLANNED' && (
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => startWo(w.id)}>Start</button>
                    )}
                    {canWrite && canCreatePr && !w.parts_pr_id && w.status !== 'COMPLETED' && (
                      <button type="button" className="btn btn-secondary btn-sm" onClick={() => orderSpareParts(w.id)}>
                        Order parts (PR)
                      </button>
                    )}
                    {canWrite && w.status !== 'COMPLETED' && (
                      <button type="button" className="btn btn-primary btn-sm" onClick={() => completeWo(w.id)}>
                        Complete
                      </button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {createOpen && (
        <Modal open onClose={() => setCreateOpen(false)} title="Plan maintenance work order">
          <form onSubmit={createWo}>
            <div className="form-group">
              <label>Machine</label>
              <select required value={machineId} onChange={(e) => setMachineId(e.target.value)}>
                <option value="" disabled hidden>Select machine…</option>
                {machines.map((m) => (
                  <option key={m.id} value={m.id}>{m.code} — {m.name}</option>
                ))}
              </select>
            </div>
            <div className="form-group">
              <label>Scheduled date</label>
              <input type="date" value={scheduledFor} onChange={(e) => setScheduledFor(e.target.value)} />
            </div>
            <div className="form-group">
              <label>Notes</label>
              <textarea rows={2} value={notes} onChange={(e) => setNotes(e.target.value)} />
            </div>
            <div className="modal-footer">
              <button type="button" className="btn btn-secondary" onClick={() => setCreateOpen(false)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Create work order</button>
            </div>
          </form>
        </Modal>
      )}
    </section>
  );
}
