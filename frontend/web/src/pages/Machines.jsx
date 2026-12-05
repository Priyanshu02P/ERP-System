import { useCallback, useEffect, useState } from 'react';
import { api } from '../api';
import { useAppData } from '../state/AppDataContext';
import { useAuth } from '../state/AuthContext';
import { useToast } from '../state/ToastContext';
import { fmtNum } from '../utils/format';
import { ConfidenceChip, DemoDataRibbon, TierBadge } from '../components/ModelInsightsUI';
import { PBadge } from '../components/Badges';
import Modal from '../components/Modal';
import stats from '../data/modelStats.json';

const topImportances = stats.maintenance.importance_top || [];

function RulCurveSvg({ history, revealTrue }) {
  if (!history || history.length === 0) return <p className="hint-text">No health history recorded yet.</p>;
  const W = 560, H = 190, P = { l: 42, r: 14, t: 14, b: 26 };
  const cycles = history.map((h) => h.cycle);
  const minC = Math.min(...cycles);
  const maxC = Math.max(...cycles, minC + 1);
  const x = (c) => P.l + ((c - minC) / (maxC - minC)) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - Math.min(130, Math.max(0, v)) / 130) * (H - P.t - P.b);

  return (
    <svg className="md-line" viewBox={`0 0 ${W} ${H}`} role="img" aria-label="RUL degradation curve">
      {/* 60-cycle MODERATE band & 30-cycle HIGH band */}
      <rect x={P.l} y={y(60)} width={W - P.l - P.r} height={y(30) - y(60)} fill="rgba(124, 147, 201, 0.10)" />
      <rect x={P.l} y={y(30)} width={W - P.l - P.r} height={y(0) - y(30)} fill="rgba(232, 169, 62, 0.12)" />
      <line x1={P.l} x2={W - P.r} y1={y(30)} y2={y(30)} stroke="var(--warning)" strokeDasharray="4 4" strokeWidth="1" />
      <line x1={P.l} x2={W - P.r} y1={y(60)} y2={y(60)} stroke="var(--info)" strokeDasharray="4 4" strokeWidth="1" />
      {[0, 30, 60, 90, 125].map((tick) => (
        <g key={tick}>
          <line x1={P.l} x2={W - P.r} y1={y(tick)} y2={y(tick)} className="md-grid" />
          <text x={P.l - 6} y={y(tick) + 4} textAnchor="end" className="md-axis">{tick}</text>
        </g>
      ))}
      <polyline
        fill="none"
        stroke="var(--accent)"
        strokeWidth="2.4"
        points={history.map((h) => `${x(h.cycle)},${y(h.rul_pred)}`).join(' ')}
      />
      {revealTrue && history.some((h) => h.rul_true != null) && (
        <polyline
          fill="none"
          stroke="var(--warning)"
          strokeWidth="1.8"
          strokeDasharray="5 4"
          points={history.filter((h) => h.rul_true != null).map((h) => `${x(h.cycle)},${y(Math.min(130, h.rul_true))}`).join(' ')}
        />
      )}
      {history.map((h) => (
        <circle key={h.id} cx={x(h.cycle)} cy={y(h.rul_pred)} r="3" fill="var(--accent)" />
      ))}
      <text x={P.l} y={H - 6} className="md-axis">Cycle {minC}</text>
      <text x={W - P.r} y={H - 6} textAnchor="end" className="md-axis">Cycle {maxC}</text>
    </svg>
  );
}

export default function Machines({ onNavigate }) {
  const { machines, loadMachines, loadMaintenanceAlerts, loadMaintKPIs, loadLogs } = useAppData();
  const { hasPerm } = useAuth();
  const toast = useToast();

  const [selected, setSelected] = useState(null);
  const [history, setHistory] = useState([]);
  const [spareParts, setSpareParts] = useState([]);
  const [revealGT, setRevealGT] = useState(false);
  const [advancing, setAdvancing] = useState(false);

  const canWrite = hasPerm('machine:write');

  const openMachine = useCallback(async (m, reveal = revealGT) => {
    setSelected(m);
    try {
      const [hist, parts] = await Promise.all([
        api(`/machines/${m.id}/health/history?reveal_ground_truth=${reveal}`),
        api(`/machines/${m.id}/spare-parts`),
      ]);
      setHistory(hist || []);
      setSpareParts(parts || []);
    } catch (err) {
      toast(err.message, 'error');
    }
  }, [revealGT, toast]);

  useEffect(() => {
    if (selected) {
      const updated = machines.find((x) => x.id === selected.id);
      if (updated) setSelected(updated);
    }
  }, [machines]); // eslint-disable-line react-hooks/exhaustive-deps

  const advanceOne = async (machineId, cycles) => {
    setAdvancing(true);
    try {
      await api(`/machines/${machineId}/replay/advance`, {
        method: 'POST',
        body: JSON.stringify({ cycles }),
      });
      toast(`Advanced replay +${cycles} cycles.`);
      await Promise.all([loadMachines(), loadMaintenanceAlerts(), loadMaintKPIs(), loadLogs()]);
      if (selected && selected.id === machineId) {
        await openMachine(selected, revealGT);
      }
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      setAdvancing(false);
    }
  };

  const advanceAll = async (cycles) => {
    setAdvancing(true);
    try {
      const replayMachines = machines.filter((m) => m.provider === 'REPLAY');
      await Promise.all(
        replayMachines.map((m) =>
          api(`/machines/${m.id}/replay/advance`, {
            method: 'POST',
            body: JSON.stringify({ cycles }),
          })
        )
      );
      toast(`Demo clock advanced all ${replayMachines.length} machines by +${cycles} cycles.`);
      await Promise.all([loadMachines(), loadMaintenanceAlerts(), loadMaintKPIs(), loadLogs()]);
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      setAdvancing(false);
    }
  };

  return (
    <section className="page active">
      <div className="page-header">
        <div>
          <h1>Machines & Health</h1>
          <p>Predictive maintenance remaining useful life (RUL) and failure probability per machine.</p>
        </div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => loadMachines()}>⟳ Refresh</button>
          {canWrite && machines.length > 0 && (
            <>
              <button className="btn btn-secondary" disabled={advancing} onClick={() => advanceAll(10)}>
                ⏱ Demo clock +10
              </button>
              <button className="btn btn-primary" disabled={advancing} onClick={() => advanceAll(25)}>
                ⏱ Demo clock +25
              </button>
            </>
          )}
        </div>
      </div>

      <DemoDataRibbon
        isSimulated
        modelStatus="results"
        text="Benchmark data (NASA C-MAPSS FD001), not your machines. Risk-tier thresholds are illustrative."
        modelId="pm-rul"
        onOpenDocs={onNavigate}
      />

      {machines.length === 0 ? (
        <div className="card"><div className="empty-state"><p>No machines loaded yet. Load the analytics pack to populate machines.</p></div></div>
      ) : (
        <div className="p3-machine-grid">
          {machines.map((m) => {
            const pFail = m.latest_p_fail_30 ?? 0;
            const tier = m.latest_tier || 'LOW';
            return (
              <div key={m.id} className={`card p3-machine-card tier-${tier.toLowerCase()}`}>
                <div className="p3-mc-head">
                  <div>
                    <div className="mono p3-mc-code">{m.code}</div>
                    <h3>{m.name}</h3>
                    <div className="hint-text">{m.plant}</div>
                  </div>
                  <TierBadge tier={tier} />
                </div>

                <div className="p3-mc-metrics">
                  <div>
                    <span className="stat-label">Estimated RUL</span>
                    <div className="mono p3-rul-val">
                      {m.latest_rul_pred != null ? `${fmtNum(m.latest_rul_pred)} ± ${fmtNum(m.latest_rul_spread)}` : '—'}
                      <span className="hint-text"> {m.cycle_unit}</span>
                    </div>
                  </div>
                  <div>
                    <span className="stat-label">P(fail ≤ 30 cycles)</span>
                    <div className="mono p3-rul-val">{(pFail * 100).toFixed(1)}%</div>
                  </div>
                </div>

                <div className="p3-gauge">
                  <div
                    className="p3-gauge-fill"
                    style={{
                      width: `${Math.round(pFail * 100)}%`,
                      background: tier === 'CRITICAL' ? 'var(--danger)' : tier === 'HIGH' ? 'var(--warning)' : tier === 'MODERATE' ? 'var(--info)' : 'var(--accent)',
                    }}
                  />
                </div>

                <div className="p3-mc-foot">
                  <div className="p3-mc-chips">
                    <ConfidenceChip confidence={m.latest_confidence} />
                    <span className="pbadge pbadge-neutral mono">Cursor: {m.replay_cursor}</span>
                    {m.open_alert_id && <PBadge status={m.open_alert_status || 'OPEN'} />}
                  </div>
                  <div className="cell-actions">
                    {canWrite && (
                      <button type="button" className="btn btn-secondary btn-sm" disabled={advancing} onClick={() => advanceOne(m.id, 10)}>
                        +10
                      </button>
                    )}
                    <button type="button" className="btn btn-ghost btn-sm" onClick={() => openMachine(m)}>
                      Inspect
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {selected && (
        <Modal open onClose={() => setSelected(null)} title={`${selected.code} — ${selected.name}`} wide>
          <div className="p3-detail-stack">
            <div className="p3-mc-chips">
              <TierBadge tier={selected.latest_tier} />
              <ConfidenceChip confidence={selected.latest_confidence} />
              <PBadge status={selected.status} />
              <span className="pbadge pbadge-neutral mono">Cycle {selected.replay_cursor}</span>
              {canWrite && (
                <label className="checkbox-chip" style={{ marginLeft: 'auto' }}>
                  <input
                    type="checkbox"
                    checked={revealGT}
                    onChange={(e) => {
                      const next = e.target.checked;
                      setRevealGT(next);
                      openMachine(selected, next);
                    }}
                  />
                  Reveal demo ground truth
                </label>
              )}
            </div>

            <div>
              <div className="detail-section-label">RUL trajectory over cycles (30/60-cycle risk bands)</div>
              <RulCurveSvg history={history} revealTrue={revealGT} />
            </div>

            <div>
              <div className="detail-section-label">Top contributing sensor drivers (global RF importance)</div>
              <div className="md-bars">
                {topImportances.slice(0, 5).map((f) => {
                  const baseKey = f.feature.replace(/_(rmean|rstd)$/, '');
                  const friendly = selected.sensor_labels?.[baseKey] || f.feature;
                  return (
                    <div className="md-bar-row" key={f.feature}>
                      <div className="md-bar-label">{friendly} <span className="mono hint-text">({f.feature})</span></div>
                      <div className="md-bar-track">
                        <div className="md-bar-fill" style={{ width: `${Math.min(100, f.importance * 160)}%`, background: 'var(--accent)' }} />
                      </div>
                      <div className="md-bar-val mono">{(f.importance * 100).toFixed(1)}%</div>
                    </div>
                  );
                })}
              </div>
            </div>

            <div>
              <div className="detail-section-label">Configured spare parts</div>
              {spareParts.length === 0 ? (
                <p className="hint-text">No spare parts linked to this machine.</p>
              ) : (
                <table className="detail-items-table">
                  <thead><tr><th>Product</th><th>Qty / service</th><th>Available OK stock</th></tr></thead>
                  <tbody>
                    {spareParts.map((sp) => (
                      <tr key={sp.id}>
                        <td>{sp.product_code} — {sp.product_name}</td>
                        <td className="mono">{fmtNum(sp.qty_per_service)}</td>
                        <td className="mono">{fmtNum(sp.available_stock)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>

            <div className="modal-footer">
              {selected.open_alert_id && (
                <button type="button" className="btn btn-secondary" onClick={() => { setSelected(null); onNavigate('maint-alerts'); }}>
                  View open alert →
                </button>
              )}
              {canWrite && (
                <button type="button" className="btn btn-primary" disabled={advancing} onClick={() => advanceOne(selected.id, 10)}>
                  Advance +10 cycles
                </button>
              )}
              <button type="button" className="btn btn-secondary" onClick={() => setSelected(null)}>Close</button>
            </div>
          </div>
        </Modal>
      )}
    </section>
  );
}
