import { useMemo, useState } from 'react';
import { api } from '../api';
import { useAppData } from '../state/AppDataContext';
import { useAuth } from '../state/AuthContext';
import { useToast } from '../state/ToastContext';
import { fmtNum } from '../utils/format';
import { DemoDataRibbon } from '../components/ModelInsightsUI';
import Modal from '../components/Modal';

const GRADE_TONE = { A: 'good', B: 'progress', C: 'bad' };

function ForecastLineSvg({ points }) {
  if (!points || points.length === 0) return <p className="hint-text">No monthly forecast series loaded.</p>;
  const W = 540, H = 190, P = { l: 44, r: 16, t: 16, b: 28 };
  const vals = points.flatMap((p) => [p.forecast_units, p.plan_units]);
  const minV = 0;
  const maxV = Math.max(...vals, 10) * 1.15;
  const x = (i) => P.l + (i * (W - P.l - P.r)) / Math.max(1, points.length - 1);
  const y = (v) => P.t + (1 - (v - minV) / (maxV - minV)) * (H - P.t - P.b);

  return (
    <div>
      <div className="md-legend">
        <span><i style={{ background: 'var(--accent)' }} />Forecast units</span>
        <span><i style={{ background: 'var(--warning)' }} />Financial plan units</span>
      </div>
      <svg className="md-line" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="12-month demand forecast vs plan">
        {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
          const val = Math.round(maxV * frac);
          return (
            <g key={frac}>
              <line x1={P.l} x2={W - P.r} y1={y(val)} y2={y(val)} className="md-grid" />
              <text x={P.l - 6} y={y(val) + 4} textAnchor="end" className="md-axis">{val}</text>
            </g>
          );
        })}
        <polyline
          fill="none"
          stroke="var(--warning)"
          strokeWidth="2"
          strokeDasharray="5 4"
          points={points.map((p, i) => `${x(i)},${y(p.plan_units)}`).join(' ')}
        />
        <polyline
          fill="none"
          stroke="var(--accent)"
          strokeWidth="2.4"
          points={points.map((p, i) => `${x(i)},${y(p.forecast_units)}`).join(' ')}
        />
        {points.map((p, i) => (
          <g key={p.month}>
            <circle cx={x(i)} cy={y(p.forecast_units)} r="2.6" fill="var(--accent)" />
            {i % 2 === 0 && (
              <text x={x(i)} y={H - 8} textAnchor="middle" className="md-axis">{p.month.slice(5)}</text>
            )}
          </g>
        ))}
      </svg>
    </div>
  );
}

export default function Replenishment({ onNavigate }) {
  const { replenishment, loadReplenishment, loadPRs, loadLogs } = useAppData();
  const { hasPerm } = useAuth();
  const toast = useToast();

  const [gradeFilter, setGradeFilter] = useState('');
  const [selectedIds, setSelectedIds] = useState([]);
  const [ackStale, setAckStale] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [chartItem, setChartItem] = useState(null);
  const [chartPoints, setChartPoints] = useState([]);

  const canCreatePr = hasPerm('pr:create');
  const items = replenishment?.items || [];

  const filtered = useMemo(() => {
    return items.filter((i) => !gradeFilter || i.reliability_grade === gradeFilter);
  }, [items, gradeFilter]);

  const toggleSelect = (item) => {
    if (item.reliability_grade === 'C') return;
    setSelectedIds((prev) =>
      prev.includes(item.product_id) ? prev.filter((id) => id !== item.product_id) : [...prev, item.product_id]
    );
  };

  const openChart = async (item) => {
    setChartItem(item);
    try {
      const pts = await api(`/insights/demand-forecast/${item.product_id}`);
      setChartPoints(pts || []);
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  const createDraftPR = async () => {
    if (!selectedIds.length) return;
    if (replenishment?.stale && !ackStale) {
      toast('Please check "I understand this is stale" before raising a draft PR.', 'error');
      return;
    }
    setSubmitting(true);
    try {
      const pr = await api('/insights/replenishment/draft-pr', {
        method: 'POST',
        body: JSON.stringify({
          product_ids: selectedIds,
          acknowledge_stale: ackStale,
          department: 'Warehouse',
        }),
      });
      toast(`Draft PR ${pr.pr_number} created from netted replenishment quantities.`);
      setSelectedIds([]);
      await Promise.all([loadReplenishment(), loadPRs(), loadLogs()]);
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div>
      <DemoDataRibbon
        isSimulated={replenishment?.is_simulated ?? true}
        modelStatus="results"
        text="Mapped from 250-SKU hospital-pharmacy benchmark (PLN). Open-PO netting computed live."
        modelId="wms-replenish"
        onOpenDocs={onNavigate}
      />

      {replenishment?.stale && (
        <div className="p3-stale-banner" role="alert">
          <div>
            <strong>Stale replenishment run:</strong> data ends{' '}
            <span className="mono">{replenishment.data_through}</span> ({replenishment.stale_days} days old) and model assumes zero open POs.
            Netted quantities below subtract live open POs and available OK stock.
          </div>
        </div>
      )}

      <div className="toolbar">
        <select value={gradeFilter} onChange={(e) => setGradeFilter(e.target.value)}>
          <option value="">All reliability grades</option>
          <option value="A">Grade A — Automate</option>
          <option value="B">Grade B — Monitor</option>
          <option value="C">Grade C — Human review only</option>
        </select>
        <button type="button" className="btn btn-secondary" onClick={() => loadReplenishment()}>⟳ Refresh</button>
        <div className="toolbar-spacer" />
        {canCreatePr && (
          <div className="p3-draft-pr-bar">
            {replenishment?.stale && (
              <label className="checkbox-chip">
                <input type="checkbox" checked={ackStale} onChange={(e) => setAckStale(e.target.checked)} />
                I understand this is stale
              </label>
            )}
            <button
              type="button"
              className="btn btn-primary"
              disabled={submitting || selectedIds.length === 0 || (replenishment?.stale && !ackStale)}
              onClick={createDraftPR}
            >
              Create draft PR ({selectedIds.length})
            </button>
          </div>
        )}
      </div>

      <div className="table-container">
        <table>
          <thead>
            <tr>
              <th>Select</th>
              <th>SKU / Product</th>
              <th>Grade</th>
              <th>Safety stock</th>
              <th>Order-up-to</th>
              <th>Model rec.</th>
              <th>Avail / Open PO</th>
              <th>Net order qty</th>
              <th>Forecast</th>
            </tr>
          </thead>
          <tbody>
            {filtered.length === 0 ? (
              <tr><td colSpan={9}><div className="empty-state"><p>No replenishment recommendations loaded.</p></div></td></tr>
            ) : filtered.map((item) => {
              const isC = item.reliability_grade === 'C';
              const checked = selectedIds.includes(item.product_id);
              return (
                <tr key={item.id}>
                  <td>
                    <input
                      type="checkbox"
                      disabled={isC || item.net_order_qty <= 0}
                      checked={checked}
                      title={isC ? `Grade C (${item.grade_reason || 'human review required'}) cannot be bulk-selected` : ''}
                      onChange={() => toggleSelect(item)}
                    />
                  </td>
                  <td>
                    <strong>{item.product_code}</strong> — {item.product_name}
                    {item.grade_reason && <div className="hint-text">{item.grade_reason}</div>}
                  </td>
                  <td>
                    <span className={`pbadge pbadge-${GRADE_TONE[item.reliability_grade]}`}>
                      Grade {item.reliability_grade}
                    </span>
                  </td>
                  <td className="mono">{fmtNum(item.safety_stock)}</td>
                  <td className="mono">{fmtNum(item.order_up_to)}</td>
                  <td className="mono">{fmtNum(item.recommended_order_qty)} <span className="hint-text">{item.unit_code || ''}</span></td>
                  <td className="mono">{fmtNum(item.available_stock)} / {fmtNum(item.open_po_qty)}</td>
                  <td className="mono"><strong>{fmtNum(item.net_order_qty)}</strong></td>
                  <td>
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => openChart(item)}>
                      12m curve
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {chartItem && (
        <Modal
          open
          onClose={() => setChartItem(null)}
          title={`${chartItem.product_code} — 12-month forecast vs plan`}
        >
          <ForecastLineSvg points={chartPoints} />
          <p className="hint-text" style={{ marginTop: '0.7rem' }}>
            Pack currency: {chartItem.currency} · As-of: {chartItem.as_of}
          </p>
          <div className="modal-footer">
            <button type="button" className="btn btn-secondary" onClick={() => setChartItem(null)}>Close</button>
          </div>
        </Modal>
      )}
    </div>
  );
}
