import { useEffect, useMemo, useState } from 'react';
import { useAppData } from '../state/AppDataContext';
import { useToast } from '../state/ToastContext';
import { useOverlay } from '../state/OverlayContext';
import { api } from '../api';
import { byId, fmtDate, fmtNum } from '../utils/format';
import { productLabel } from '../utils/options';
import { PBadge } from '../components/Badges';
import { DetailMeta } from '../components/DetailModal';
import Modal from '../components/Modal';
import LineItemsBuilder, { blankRow, collectRows } from '../components/LineItemsBuilder';

export default function GoodsReceipts({ onNavigate, navParams }) {
  const {
    goodsReceipts,
    purchaseOrders,
    suppliers,
    products,
    weldScreenings,
    loadGRNs,
    loadPOs,
    loadInventory,
    loadLogs,
  } = useAppData();
  const toast = useToast();
  const { openDetailModal, closeDetailModal } = useOverlay();

  const [search, setSearch] = useState('');
  const [createOpen, setCreateOpen] = useState(false);
  const [prefillPoId, setPrefillPoId] = useState(null);

  useEffect(() => {
    if (navParams?.poId) { setPrefillPoId(navParams.poId); setCreateOpen(true); }
  }, [navParams]);

  const rows = goodsReceipts.filter(g => {
    if (search && !g.grn_number.toLowerCase().includes(search.trim().toLowerCase())) return false;
    return true;
  }).sort((a, b) => new Date(b.created_at) - new Date(a.created_at));

  const poById = useMemo(() => byId(purchaseOrders), [purchaseOrders]);
  const screeningByGrn = useMemo(() => {
    const map = {};
    (weldScreenings || []).forEach((s) => {
      if (!map[s.grn_id]) map[s.grn_id] = s;
    });
    return map;
  }, [weldScreenings]);
  const receivablePOs = purchaseOrders.filter(p => ['CONFIRMED', 'PARTIALLY_RECEIVED'].includes(p.status));

  const openDetail = (g) => {
    const po = poById[g.po_id];
    const poItemById = byId(po?.items || []);
    const scr = screeningByGrn[g.id];
    const itemsHtml = (
      <table className="detail-items-table">
        <thead><tr><th>Product</th><th>Received</th><th>Variance</th><th>Batch</th></tr></thead>
        <tbody>
          {g.items.map((i, idx) => {
            const poItem = poItemById[i.po_item_id];
            return (
              <tr key={idx}>
                <td>{poItem ? productLabel(products, poItem.product_id) : `PO Line #${i.po_item_id}`}</td>
                <td className="mono">{fmtNum(i.received_quantity)}</td>
                <td className="mono">{fmtNum(i.variance_quantity)}</td>
                <td className="mono">{i.vendor_batch_number || '—'}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    );
    const actions = [
      ...(scr ? [
        <button key="ws" className="btn btn-secondary btn-sm" onClick={() => { closeDetailModal(); onNavigate('weld-screening', { screeningId: scr.id }); }}>
          Open weld screening ({scr.ws_number})
        </button>,
      ] : []),
      <button key="qc" className="btn btn-primary btn-sm" onClick={() => { closeDetailModal(); onNavigate('quality-inspections', { grnId: g.id }); }}>Run quality check</button>,
    ];
    openDetailModal({
      title: `GRN ${g.grn_number}`,
      body: (
        <>
          <DetailMeta pairs={[
            ['Purchase order', po?.po_number || '#' + g.po_id],
            ['Received date', fmtDate(g.received_at)],
            ['Received by', g.received_by || '—'],
            ['Status', <PBadge status={g.status} key="s" />],
            ...(scr ? [['Weld AI', <PBadge status={scr.status} key="ws" />]] : []),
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
        <div><h1>Goods receipts</h1><p>Record what physically arrived against a confirmed purchase order.</p></div>
        <div className="page-header-actions">
          <button className="btn btn-secondary" onClick={() => loadGRNs()}>⟳ Refresh</button>
          <button className="btn btn-primary" onClick={() => { setPrefillPoId(null); setCreateOpen(true); }}>+ Log goods receipt</button>
        </div>
      </div>
      <div className="toolbar">
        <div className="search-wrap"><span className="search-icon">⌕</span>
          <input type="text" placeholder="Search by GRN number…" value={search} onChange={(e) => setSearch(e.target.value)} /></div>
        <div className="toolbar-spacer"></div>
        <span className="result-count">{rows.length} of {goodsReceipts.length} receipts</span>
      </div>
      <div className="table-container">
        <table>
          <thead><tr><th>GRN number</th><th>Purchase order</th><th>Received date</th><th>Status</th><th>AI Screening</th><th>Actions</th></tr></thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td colSpan={6}><div className="empty-state"><div className="empty-icon">⇩</div><p>No goods receipts logged yet.</p></div></td></tr>
            ) : rows.map(g => {
              const scr = screeningByGrn[g.id];
              return (
                <tr key={g.id}>
                  <td className="mono">{g.grn_number}</td>
                  <td className="mono">{poById[g.po_id]?.po_number || '#' + g.po_id}</td>
                  <td className="mono">{fmtDate(g.received_at)}</td>
                  <td><PBadge status={g.status} /></td>
                  <td>
                    {scr ? (
                      <button
                        type="button"
                        className="pbadge pbadge-info"
                        style={{ cursor: 'pointer', border: 'none' }}
                        onClick={() => onNavigate('weld-screening', { screeningId: scr.id })}
                      >
                        AI pre-screen ready · {scr.status === 'REVIEWED' ? 'Reviewed' : 'Pending'}
                      </button>
                    ) : <span className="hint-text">—</span>}
                  </td>
                  <td><div className="cell-actions"><button className="btn btn-ghost btn-sm" onClick={() => openDetail(g)}>View</button></div></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {createOpen && (
        <GRNCreateModal
          purchaseOrders={receivablePOs} suppliers={suppliers} products={products} prefillPoId={prefillPoId}
          onClose={() => setCreateOpen(false)}
          onSubmit={async (body) => {
            try {
              await api('/goods-receipts', { method: 'POST', body: JSON.stringify(body) });
              setCreateOpen(false); toast('Goods receipt logged.');
              await Promise.all([loadGRNs(), loadPOs(), loadInventory(), loadLogs()]);
            } catch (err) { toast(err.message, 'error'); }
          }}
        />
      )}
    </section>
  );
}

function GRNCreateModal({ purchaseOrders, suppliers, products, prefillPoId, onClose, onSubmit }) {
  const [poId, setPoId] = useState(prefillPoId ? String(prefillPoId) : '');
  const [vendorInvoiceRef, setVendorInvoiceRef] = useState('');
  const [rows, setRows] = useState([]);

  const po = purchaseOrders.find(p => String(p.id) === poId) || null;
  const productsById = byId(products);

  const fields = useMemo(() => ([
    {
      key: 'po_item_id',
      label: 'PO Line Item',
      type: 'select',
      numeric: true,
      options: po ? po.items.map(i => ({ value: String(i.id), label: productsById[i.product_id]?.name || '#' + i.product_id })) : [],
    },
    { key: 'received_quantity', label: 'Qty received', type: 'number', step: 'any', min: 0, numeric: true },
    { key: 'vendor_batch_number', label: 'Batch number', required: false },
  ]), [po]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (po) {
      setRows(po.items.filter(i => i.line_status !== 'COMPLETE').map(i => blankRow(fields, {
        po_item_id: String(i.id),
        received_quantity: String(Number(i.quantity) - Number(i.received_quantity || 0)),
      })));
    } else {
      setRows([]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [poId]);

  const submit = (e) => {
    e.preventDefault();
    if (!poId) return;
    const items = collectRows(rows, fields).map(i => ({
      po_item_id: Number(i.po_item_id),
      received_quantity: Number(i.received_quantity),
      vendor_batch_number: i.vendor_batch_number || undefined,
    }));
    if (!items.length) return;
    onSubmit({ po_id: Number(poId), vendor_invoice_ref: vendorInvoiceRef || undefined, items });
  };

  return (
    <Modal open onClose={onClose} title="Log goods receipt" wide>
      <form onSubmit={submit}>
        <div className="form-row-2">
          <div className="form-group"><label>Purchase order</label>
            <select required value={poId} onChange={(e) => setPoId(e.target.value)}>
              <option value="" disabled hidden>Select…</option>
              {purchaseOrders.map(p => <option key={p.id} value={p.id}>{p.po_number} — {suppliers.find(s => s.id === p.supplier_id)?.name || ''}</option>)}
            </select>
          </div>
          <div className="form-group"><label>Vendor invoice ref (optional)</label><input type="text" value={vendorInvoiceRef} onChange={(e) => setVendorInvoiceRef(e.target.value)} /></div>
        </div>
        <div className="form-subhead">Line items</div>
        {po ? (
          <LineItemsBuilder label="Received items" fields={fields} rows={rows} setRows={setRows} />
        ) : <div className="hint-text">Select a purchase order to populate its ordered items.</div>}
        <div className="modal-footer">
          <button type="button" className="btn btn-secondary" onClick={onClose}>Cancel</button>
          <button type="submit" className="btn btn-primary">Log receipt</button>
        </div>
      </form>
    </Modal>
  );
}
