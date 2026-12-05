import { useMemo, useState } from 'react';
import { api } from '../api';
import { useAppData } from '../state/AppDataContext';
import { useToast } from '../state/ToastContext';
import { fmtDate, fmtNum, money } from '../utils/format';
import { DemoDataRibbon } from '../components/ModelInsightsUI';
import { PBadge } from '../components/Badges';
import Modal from '../components/Modal';

export default function PriceAnomalies({ onNavigate }) {
  const { priceAnomalies, loadProcurementInsights, loadLogs } = useAppData();
  const toast = useToast();

  const [filter, setFilter] = useState('');
  const [target, setTarget] = useState(null);
  const [dispValue, setDispValue] = useState('CONFIRMED');
  const [note, setNote] = useState('');

  const rows = useMemo(() => {
    return (priceAnomalies || []).filter((r) => !filter || r.disposition === filter);
  }, [priceAnomalies, filter]);

  const submitDisposition = async (e) => {
    e.preventDefault();
    if (!target) return;
    try {
      await api(`/insights/price-anomalies/${target.id}/disposition`, {
        method: 'POST',
        body: JSON.stringify({ disposition: dispValue, note: note.trim() || undefined }),
      });
      toast(`Marked ${dispValue}.`);
      setTarget(null);
      setNote('');
      await Promise.all([loadProcurementInsights(), loadLogs()]);
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  return (
    <section className="page active">
      <div className="page-header">
        <div>
          <h1>Price anomalies</h1>
          <p>Unsupervised price-gap and quantity-spike review queue (top 5% alert budget).</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => loadProcurementInsights()}>⟳ Refresh</button>
          <a className="btn btn-secondary" href="/api/v1/insights/price-anomalies/export.jsonl" download="price_anomaly_labels.jsonl">
            Export labels JSONL
          </a>
        </div>
      </div>

      <DemoDataRibbon
        isSimulated
        modelStatus="pending"
        text="Built · not yet run. Synthetic demo outputs using quotation vs PO rate as negotiated-price proxy."
        modelId="proc-price"
        onOpenDocs={onNavigate}
      />

      <div className="toolbar">
        <select value={filter} onChange={(e) => setFilter(e.target.value)}>
          <option value="">All dispositions</option>
          <option value="PENDING">Pending review</option>
          <option value="CONFIRMED">Confirmed anomaly</option>
          <option value="FALSE_POSITIVE">False positive</option>
        </select>
        <div className="toolbar-spacer" />
        <span className="result-count">{rows.length} anomalies</span>
      </div>

      <div className="table-container">
        <table>
          <thead>
            <tr>
              <th>PO #</th>
              <th>Supplier / Product</th>
              <th>Score</th>
              <th>Reason</th>
              <th>PO Rate vs Ref</th>
              <th>Qty</th>
              <th>Disposition</th>
              <th>Actions</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td colSpan={8}><div className="empty-state"><p>No price anomalies in queue.</p></div></td></tr>
            ) : rows.map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.po_number || `#${r.po_id}`}</td>
                <td>
                  <strong>{r.supplier_name || '—'}</strong>
                  <div className="hint-text">{r.product_name || '—'}</div>
                </td>
                <td className="mono"><strong>{(r.anomaly_score * 100).toFixed(0)}%</strong></td>
                <td>{r.reason}</td>
                <td className="mono">{money(r.unit_price)} <span className="hint-text">vs {money(r.reference_price)}</span></td>
                <td className="mono">{fmtNum(r.quantity)}</td>
                <td>
                  <PBadge status={r.disposition} />
                  {r.disposition_by && <div className="hint-text">{r.disposition_by} · {fmtDate(r.disposition_at)}</div>}
                </td>
                <td>
                  <div className="cell-actions">
                    <button
                      type="button"
                      className="btn btn-secondary btn-sm"
                      onClick={() => { setTarget(r); setDispValue('CONFIRMED'); setNote(r.disposition_note || ''); }}
                    >
                      Confirm
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => { setTarget(r); setDispValue('FALSE_POSITIVE'); setNote(r.disposition_note || ''); }}
                    >
                      False positive
                    </button>
                  </div>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {target && (
        <Modal open onClose={() => setTarget(null)} title={`Label anomaly — ${target.po_number || '#' + target.po_id}`}>
          <form onSubmit={submitDisposition}>
            <div className="form-group">
              <label>Disposition</label>
              <select value={dispValue} onChange={(e) => setDispValue(e.target.value)}>
                <option value="CONFIRMED">CONFIRMED (true anomaly)</option>
                <option value="FALSE_POSITIVE">FALSE_POSITIVE</option>
              </select>
            </div>
            <div className="form-group">
              <label>Analyst note (optional)</label>
              <textarea rows={2} value={note} onChange={(e) => setNote(e.target.value)} />
            </div>
            <div className="modal-footer">
              <button type="button" className="btn btn-secondary" onClick={() => setTarget(null)}>Cancel</button>
              <button type="submit" className="btn btn-primary">Save label</button>
            </div>
          </form>
        </Modal>
      )}
    </section>
  );
}
