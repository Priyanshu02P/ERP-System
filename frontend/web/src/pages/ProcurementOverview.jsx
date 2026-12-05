import { useAppData } from '../state/AppDataContext';
import { fmtNum, money } from '../utils/format';
import { productLabel } from '../utils/options';
import { DemoDataRibbon } from '../components/ModelInsightsUI';

export default function ProcurementOverview({ onNavigate }) {
  const { procKPIs, reorderSuggestions, spendForecast, products, loadProcurementOverview, loadProcurementInsights } = useAppData();

  const maxSpend = Math.max(...(spendForecast || []).map((s) => s.ci_high), 1);

  return (
    <section className="page active">
      <div className="page-header">
        <div><h1>Procurement overview</h1><p>Key metrics across the buy-side workflow, plus products that need reordering.</p></div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => { loadProcurementOverview(); loadProcurementInsights(); }}>⟳ Refresh</button>
        </div>
      </div>

      <div className="stats-row">
        <div className="stat-card"><span className="stat-label">Pending PRs</span><span className="stat-val">{procKPIs?.pending_prs ?? '—'}</span></div>
        <div className="stat-card"><span className="stat-label">POs awaiting GRN</span><span className="stat-val">{procKPIs?.pos_awaiting_grn ?? '—'}</span></div>
        <div className="stat-card"><span className="stat-label">GRNs awaiting QC</span><span className="stat-val">{procKPIs?.grns_awaiting_qc ?? '—'}</span></div>
        <div className="stat-card"><span className="stat-label">Overdue deliveries</span><span className="stat-val">{procKPIs?.overdue_deliveries ?? '—'}</span></div>
      </div>

      {spendForecast && spendForecast.length > 0 && (
        <div className="card" style={{ marginBottom: '1.25rem' }}>
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '0.7rem' }}>
            <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.05rem' }}>3-month spend forecast (90% interval)</h2>
            <button className="btn btn-ghost btn-sm" onClick={() => onNavigate('price-anomalies')}>Price anomalies →</button>
          </div>
          <DemoDataRibbon
            isSimulated
            modelStatus="pending"
            text="Simulated output (built · not yet run)."
            modelId="proc-spend"
            onOpenDocs={onNavigate}
          />
          <div className="md-bars">
            {spendForecast.map((s) => (
              <div className="md-bar-row" key={s.id}>
                <div className="md-bar-label mono">{s.month} ({s.category})</div>
                <div className="md-bar-track">
                  <div className="md-bar-fill" style={{ width: `${Math.min(100, (s.forecast_spend / maxSpend) * 100)}%`, background: 'var(--accent)' }} />
                </div>
                <div className="md-bar-val mono">
                  {money(s.forecast_spend)} <span className="hint-text">[{money(s.ci_low)}–{money(s.ci_high)}]</span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      <div className="card">
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '1rem' }}>
          <h2 style={{ fontFamily: 'var(--font-display)', fontSize: '1.05rem' }}>Reorder suggestions (threshold-based)</h2>
          <button className="btn btn-ghost btn-sm" onClick={() => onNavigate('requisitions')}>Go to requisitions →</button>
        </div>
        {reorderSuggestions.length === 0 ? (
          <div className="empty-state"><div className="empty-icon">⌘</div><p>No products currently need reordering.</p></div>
        ) : (
          <div className="table-container" style={{ boxShadow: 'none', border: 'none' }}>
            <table>
              <thead><tr><th>Product</th><th>Available</th><th>Reorder level</th><th>Suggested qty</th></tr></thead>
              <tbody>
                {reorderSuggestions.map((s, i) => (
                  <tr key={i}>
                    <td>{s.product_id ? productLabel(products, s.product_id) : (s.product_name || '—')}</td>
                    <td className="mono">{fmtNum(s.available_stock)}</td>
                    <td className="mono">{fmtNum(s.reorder_level)}</td>
                    <td className="mono">{fmtNum(s.reorder_quantity)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  );
}
