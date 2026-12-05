import { useEffect, useMemo, useState } from 'react';
import { useAppData } from '../state/AppDataContext';
import { useAuth } from '../state/AuthContext';
import { useToast } from '../state/ToastContext';
import { useOverlay } from '../state/OverlayContext';
import { api } from '../api';
import { byId, fmtDate, fmtNum } from '../utils/format';
import { locationOptionsFlat, productLabel } from '../utils/options';
import { PBadge } from '../components/Badges';
import { DetailMeta } from '../components/DetailModal';
import Modal from '../components/Modal';

export default function QualityInspections({ onNavigate, navParams }) {
  const {
    qualityInspections,
    goodsReceipts,
    purchaseOrders,
    products,
    locations,
    warehouses,
    manufacturers,
    weldScreenings,
    loadQCs,
    loadGRNs,
    loadInventory,
    loadLogs,
  } = useAppData();
  const { hasPerm } = useAuth();
  const toast = useToast();
  const { openDetailModal, closeDetailModal } = useOverlay();

  const [search, setSearch] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [prefillGrnId, setPrefillGrnId] = useState(null);

  useEffect(() => {
    if (navParams?.grnId) {
      setPrefillGrnId(navParams.grnId);
      setCreateOpen(true);
    }
  }, [navParams]);

  const grnById = useMemo(() => byId(goodsReceipts), [goodsReceipts]);
  const poById = useMemo(() => byId(purchaseOrders), [purchaseOrders]);
  const locById = useMemo(() => byId(locations), [locations]);

  const rows = qualityInspections.filter(q => {
    if (search) {
      const qStr = search.trim().toLowerCase();
      const grnNo = (grnById[q.grn_id]?.grn_number || '').toLowerCase();
      if (!grnNo.includes(qStr) && !(q.qc_number || '').toLowerCase().includes(qStr)) return false;
    }
    return true;
  }).sort((a, b) => new Date(b.created_at) - new Date(a.created_at));

  const uninspectedGRNs = goodsReceipts.filter(
    g => g.status === 'PENDING_QC' && !qualityInspections.some(q => q.grn_id === g.id)
  );

  const approveDeviation = async (qcId) => {
    try {
      await api(`/quality-inspections/${qcId}/approve-deviation`, { method: 'POST', body: JSON.stringify({}) });
      toast('Deviation approved and inventory created.');
      closeDetailModal();
      await Promise.all([loadQCs(), loadGRNs(), loadInventory(), loadLogs()]);
    } catch (err) {
      toast(err.message, 'error');
    }
  };

  const openDetail = (q) => {
    const grn = grnById[q.grn_id];
    const po = grn ? poById[grn.po_id] : null;
    const grnItemById = byId(grn?.items || []);
    const poItemById = byId(po?.items || []);

    const hasPendingDeviation =
      !q.deviation_approved_by && q.items.some(i => i.disposition === 'DEVIATION');

    const itemsHtml = (
      <table className="detail-items-table">
        <thead>
          <tr><th>Product</th><th>Disposition</th><th>Accepted</th><th>Rejected</th><th>Location</th><th>Parameters / AI evidence</th></tr>
        </thead>
        <tbody>
          {q.items.map((i, idx) => {
            const gi = grnItemById[i.grn_item_id];
            const pi = gi ? poItemById[gi.po_item_id] : null;
            return (
              <tr key={idx}>
                <td>{pi ? productLabel(products, pi.product_id) : `GRN Item #${i.grn_item_id}`}</td>
                <td><PBadge status={i.disposition} /></td>
                <td className="mono">{fmtNum(i.accepted_quantity)}</td>
                <td className="mono">{fmtNum(i.rejected_quantity)}</td>
                <td className="mono">{locById[i.putaway_location_id]?.location_code || '—'}</td>
                <td style={{ fontSize: '0.78rem' }}>
                  {(i.parameter_results || []).map((pr, k) => (
                    <div key={k}><strong>{pr.parameter}:</strong> {pr.observed} ({pr.result})</div>
                  ))}
                  {(!i.parameter_results || i.parameter_results.length === 0) && '—'}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    );

    const actions = [];
    if (hasPendingDeviation && hasPerm('qc:approve_deviation')) {
      actions.push(
        <button key="dev" className="btn btn-primary btn-sm" onClick={() => approveDeviation(q.id)}>
          Approve deviation
        </button>
      );
    }

    openDetailModal({
      title: `${q.qc_number} — ${grn?.grn_number || '#' + q.grn_id}`,
      body: (
        <>
          <DetailMeta pairs={[
            ['QC Number', q.qc_number],
            ['Inspector', q.inspector || '—'],
            ['Inspected at', fmtDate(q.inspected_at)],
            ['Overall disposition', <PBadge status={q.overall_disposition} key="s" />],
            ...(q.deviation_approved_by ? [['Deviation approved by', `${q.deviation_approved_by} (${fmtDate(q.deviation_approved_at)})`]] : []),
          ]} />
          <div className="detail-section-label">Line items</div>{itemsHtml}
        </>
      ),
      actions,
    });
  };

  return (
    <section className="page active">
      <div className="page-header">
        <div><h1>Quality inspections</h1><p>Inspect received goods and record ACCEPT, DEVIATION, or REJECT per line.</p></div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => loadQCs()}>⟳ Refresh</button>
          {hasPerm('qc:create') && (
            <button className="btn btn-primary" onClick={() => { setPrefillGrnId(null); setCreateOpen(true); }}>+ New inspection</button>
          )}
        </div>
      </div>
      <div className="toolbar">
        <div className="search-wrap"><span className="search-icon">⌕</span>
          <input type="text" placeholder="Search by QC or GRN number…" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
        <div className="toolbar-spacer"></div>
        <span className="result-count">{rows.length} of {qualityInspections.length} inspections</span>
      </div>
      <div className="table-container">
        <table>
          <thead><tr><th>QC Number</th><th>GRN</th><th>Inspector</th><th>Inspected at</th><th>Disposition</th><th>Actions</th></tr></thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td colSpan={6}><div className="empty-state"><div className="empty-icon">✓</div><p>No quality inspections logged yet.</p></div></td></tr>
            ) : rows.map(q => (
              <tr key={q.id}>
                <td className="mono">{q.qc_number}</td>
                <td className="mono">{grnById[q.grn_id]?.grn_number || '#' + q.grn_id}</td>
                <td>{q.inspector || '—'}</td>
                <td className="mono">{fmtDate(q.inspected_at)}</td>
                <td><PBadge status={q.overall_disposition} /></td>
                <td><div className="cell-actions"><button className="btn btn-ghost btn-sm" onClick={() => openDetail(q)}>View</button></div></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {createOpen && (
        <QCCreateModal
          goodsReceipts={uninspectedGRNs}
          purchaseOrders={purchaseOrders}
          products={products}
          locations={locations}
          warehouses={warehouses}
          manufacturers={manufacturers}
          weldScreenings={weldScreenings}
          prefillGrnId={prefillGrnId}
          onNavigate={onNavigate}
          onClose={() => setCreateOpen(false)}
          onSubmit={async (body) => {
            try {
              await api('/quality-inspections', { method: 'POST', body: JSON.stringify(body) });
              setCreateOpen(false); toast('Quality inspection logged.');
              await Promise.all([loadQCs(), loadGRNs(), loadInventory(), loadLogs()]);
            } catch (err) { toast(err.message, 'error'); }
          }}
        />
      )}
    </section>
  );
}

function QCCreateModal({
  goodsReceipts,
  purchaseOrders,
  products,
  locations,
  warehouses,
  manufacturers,
  weldScreenings,
  prefillGrnId,
  onNavigate,
  onClose,
  onSubmit,
}) {
  const [grnId, setGrnId] = useState(prefillGrnId ? String(prefillGrnId) : '');
  const [lines, setLines] = useState([]);

  const grn = goodsReceipts.find(g => String(g.id) === grnId) || null;
  const poById = useMemo(() => byId(purchaseOrders), [purchaseOrders]);
  const prodById = useMemo(() => byId(products), [products]);
  const locOptions = useMemo(() => locationOptionsFlat(locations, warehouses), [locations, warehouses]);

  const screeningByGrnItem = useMemo(() => {
    const map = {};
    (weldScreenings || []).forEach((s) => {
      map[s.grn_item_id] = s;
    });
    return map;
  }, [weldScreenings]);

  useEffect(() => {
    if (!grn) {
      setLines([]);
      return;
    }
    const po = poById[grn.po_id];
    const poItemById = byId(po?.items || []);
    const defaultLoc = locOptions[0]?.value || '';
    const defaultMfg = manufacturers[0]?.id ? String(manufacturers[0].id) : '';

    setLines(grn.items.map(gi => {
      const pi = poItemById[gi.po_item_id];
      const prod = pi ? prodById[pi.product_id] : null;
      const scr = screeningByGrnItem[gi.id];
      const hasReviewed = scr && scr.status === 'REVIEWED';
      const hasNotOk = hasReviewed && scr.not_ok_count > 0;
      return {
        grn_item_id: gi.id,
        product_label: prod ? `${prod.code} — ${prod.name}` : `GRN Item #${gi.id}`,
        received_qty: Number(gi.received_quantity),
        screening: scr || null,
        screening_id: hasReviewed ? scr.id : null,
        disposition: hasNotOk ? 'DEVIATION' : 'ACCEPT',
        accepted_quantity: String(gi.received_quantity),
        rejected_quantity: '0',
        putaway_location_id: defaultLoc,
        manufacturer_id: defaultMfg,
      };
    }));
  }, [grnId]); // eslint-disable-line react-hooks/exhaustive-deps

  const updateLine = (idx, patch) => {
    setLines(prev => prev.map((l, i) => (i === idx ? { ...l, ...patch } : l)));
  };

  const submit = (e) => {
    e.preventDefault();
    if (!grnId || !lines.length) return;
    const payload = {
      grn_id: Number(grnId),
      items: lines.map(l => ({
        grn_item_id: l.grn_item_id,
        disposition: l.disposition,
        accepted_quantity: l.disposition === 'REJECT' ? 0 : Number(l.accepted_quantity || 0),
        rejected_quantity: Number(l.rejected_quantity || 0),
        putaway_location_id: l.disposition === 'REJECT' ? undefined : (l.putaway_location_id ? Number(l.putaway_location_id) : undefined),
        manufacturer_id: l.disposition === 'REJECT' ? undefined : (l.manufacturer_id ? Number(l.manufacturer_id) : undefined),
        screening_id: l.screening_id || undefined,
      })),
    };
    onSubmit(payload);
  };

  return (
    <Modal open onClose={onClose} title="New quality inspection" wide>
      <form onSubmit={submit}>
        <div className="form-group">
          <label>Goods receipt (PENDING_QC)</label>
          <select required value={grnId} onChange={(e) => setGrnId(e.target.value)}>
            <option value="" disabled hidden>Select…</option>
            {goodsReceipts.length === 0 && <option value="">No pending receipts to inspect</option>}
            {goodsReceipts.map(g => <option key={g.id} value={g.id}>{g.grn_number}</option>)}
          </select>
        </div>

        <div className="form-subhead">Line items & AI weld evidence</div>
        {!grn ? (
          <div className="hint-text">Select a goods receipt to load its received line items.</div>
        ) : (
          <div className="p3-qc-lines">
            {lines.map((l, idx) => {
              const scr = l.screening;
              const isReviewed = scr?.status === 'REVIEWED';
              const hasNotOk = isReviewed && scr.not_ok_count > 0;
              return (
                <div className="card p3-qc-line-card" key={l.grn_item_id}>
                  <div className="p3-qc-line-head">
                    <strong>{l.product_label}</strong>
                    <span className="mono hint-text">Received: {fmtNum(l.received_qty)}</span>
                  </div>

                  {scr && (
                    <div className="p3-ai-evidence-box">
                      <div>
                        <strong>AI Weld Evidence ({scr.ws_number}):</strong>{' '}
                        <PBadge status={scr.status} />{' '}
                        {isReviewed ? (
                          <span className="mono">
                            {scr.ok_count} OK, {scr.not_ok_count} NOT_OK (run {scr.run_id})
                            {hasNotOk ? ' — Suggest DEVIATION / REJECT (ACCEPT blocked)' : ' — All OK, suggest ACCEPT'}
                          </span>
                        ) : (
                          <span className="hint-text">
                            Screening not yet completed.{' '}
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              onClick={() => { onClose(); onNavigate('weld-screening', { screeningId: scr.id }); }}
                            >
                              Complete review →
                            </button>
                          </span>
                        )}
                      </div>
                    </div>
                  )}

                  <div className="form-row-2">
                    <div className="form-group">
                      <label>Disposition</label>
                      <select
                        value={l.disposition}
                        onChange={(e) => {
                          const disp = e.target.value;
                          updateLine(idx, {
                            disposition: disp,
                            accepted_quantity: disp === 'REJECT' ? '0' : String(l.received_qty),
                            rejected_quantity: disp === 'REJECT' ? String(l.received_qty) : '0',
                          });
                        }}
                      >
                        <option value="ACCEPT" disabled={hasNotOk}>
                          ACCEPT {hasNotOk ? '(blocked: NOT_OK weld image)' : ''}
                        </option>
                        <option value="DEVIATION">DEVIATION (requires supervisor approval)</option>
                        <option value="REJECT">REJECT (no inventory)</option>
                      </select>
                    </div>
                    <div className="form-group">
                      <label>Putaway location</label>
                      <select
                        disabled={l.disposition === 'REJECT'}
                        required={l.disposition !== 'REJECT'}
                        value={l.putaway_location_id}
                        onChange={(e) => updateLine(idx, { putaway_location_id: e.target.value })}
                      >
                        <option value="" disabled hidden>Select location…</option>
                        {locOptions.map(o => <option key={o.value} value={o.value}>{o.label}</option>)}
                      </select>
                    </div>
                  </div>

                  <div className="form-row-2">
                    <div className="form-group">
                      <label>Accepted quantity</label>
                      <input
                        type="number"
                        step="any"
                        min={0}
                        disabled={l.disposition === 'REJECT'}
                        value={l.accepted_quantity}
                        onChange={(e) => updateLine(idx, { accepted_quantity: e.target.value })}
                      />
                    </div>
                    <div className="form-group">
                      <label>Rejected quantity</label>
                      <input
                        type="number"
                        step="any"
                        min={0}
                        value={l.rejected_quantity}
                        onChange={(e) => updateLine(idx, { rejected_quantity: e.target.value })}
                      />
                    </div>
                  </div>

                  {l.disposition !== 'REJECT' && (
                    <div className="form-group">
                      <label>Manufacturer (for batch traceability)</label>
                      <select
                        value={l.manufacturer_id}
                        onChange={(e) => updateLine(idx, { manufacturer_id: e.target.value })}
                      >
                        <option value="">Use supplier default</option>
                        {manufacturers.map(m => <option key={m.id} value={m.id}>{m.name}</option>)}
                      </select>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        <div className="modal-footer">
          <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary" disabled={!grn}>Log inspection</button>
        </div>
      </form>
    </Modal>
  );
}
