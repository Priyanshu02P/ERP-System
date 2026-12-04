import { createContext, useCallback, useContext, useRef, useState } from 'react';
import { api } from '../api';
import { useAuth } from './AuthContext';

const AppDataCtx = createContext(null);

async function safeGet(path) {
  try {
    return await api(path);
  } catch (err) {
    if (err.status === 403 || err.status === 401) return null;
    throw err;
  }
}

export function AppDataProvider({ children }) {
  const { hasPerm, hasAnyPerm, refreshMe } = useAuth();

  const [products, setProducts] = useState([]);
  const [manufacturers, setManufacturers] = useState([]);
  const [units, setUnits] = useState([]);
  const [warehouses, setWarehouses] = useState([]);
  const [locations, setLocations] = useState([]);

  const [inventory, setInventory] = useState([]);
  const [logs, setLogs] = useState([]);

  const [suppliers, setSuppliers] = useState([]);
  const [purchaseRequisitions, setPurchaseRequisitions] = useState([]);
  const [rfqs, setRfqs] = useState([]);
  const [quotations, setQuotations] = useState([]);
  const [purchaseOrders, setPurchaseOrders] = useState([]);
  const [goodsReceipts, setGoodsReceipts] = useState([]);
  const [qualityInspections, setQualityInspections] = useState([]);
  const [vendorInvoices, setVendorInvoices] = useState([]);
  const [procKPIs, setProcKPIs] = useState(null);
  const [reorderSuggestions, setReorderSuggestions] = useState([]);

  const [loading, setLoading] = useState(false);

  const logFilterRef = useRef({ action: '', search: '', category: '', includeSandbox: false });

  const loadReferenceData = useCallback(async () => {
    const canMaster = hasPerm('masterdata:read');
    const canWh = hasPerm('warehouse:read');
    const [p, m, u, w, l] = await Promise.all([
      canMaster ? safeGet('/products?limit=500') : Promise.resolve([]),
      canMaster ? safeGet('/manufacturers?limit=500') : Promise.resolve([]),
      canMaster ? safeGet('/units?limit=500') : Promise.resolve([]),
      canWh ? safeGet('/warehouses?limit=500') : Promise.resolve([]),
      canWh ? safeGet('/locations?limit=1000') : Promise.resolve([]),
    ]);
    if (p) setProducts(p);
    if (m) setManufacturers(m);
    if (u) setUnits(u);
    if (w) setWarehouses(w);
    if (l) setLocations(l);
  }, [hasPerm]);

  const loadInventory = useCallback(async () => {
    if (!hasPerm('inventory:read')) return [];
    const inv = await safeGet('/inventory?limit=500');
    if (inv) setInventory(inv);
    return inv || [];
  }, [hasPerm]);

  const loadLogs = useCallback(async (filter) => {
    if (!hasAnyPerm('audit:read', 'audit:read_own')) return [];
    if (filter) logFilterRef.current = { ...logFilterRef.current, ...filter };
    const { action, search, category, includeSandbox } = logFilterRef.current;
    const params = new URLSearchParams({ limit: '300' });
    if (action) params.set('action', action);
    if (search) params.set('search', search);
    if (category) params.set('category', category);
    if (includeSandbox) params.set('include_sandbox', 'true');
    const l = await safeGet(`/logs?${params.toString()}`);
    if (l) setLogs(l);
    return l || [];
  }, [hasAnyPerm]);

  const loadSuppliers = useCallback(async () => {
    if (!hasPerm('supplier:read')) return [];
    const s = await safeGet('/suppliers?limit=500');
    if (s) setSuppliers(s);
    return s || [];
  }, [hasPerm]);

  const loadPRs = useCallback(async () => {
    if (!hasPerm('pr:read')) return [];
    const pr = await safeGet('/purchase-requisitions?limit=500');
    if (pr) setPurchaseRequisitions(pr);
    return pr || [];
  }, [hasPerm]);

  const loadRFQs = useCallback(async () => {
    if (!hasPerm('rfq:read')) return [];
    const r = await safeGet('/rfqs?limit=500');
    if (r) setRfqs(r);
    return r || [];
  }, [hasPerm]);

  const loadQuotations = useCallback(async () => {
    if (!hasPerm('quotation:read')) return [];
    const q = await safeGet('/quotations?limit=500');
    if (q) setQuotations(q);
    return q || [];
  }, [hasPerm]);

  const loadPOs = useCallback(async () => {
    if (!hasPerm('po:read')) return [];
    const po = await safeGet('/purchase-orders?limit=500');
    if (po) setPurchaseOrders(po);
    return po || [];
  }, [hasPerm]);

  const loadGRNs = useCallback(async () => {
    if (!hasPerm('grn:read')) return [];
    const g = await safeGet('/goods-receipts?limit=500');
    if (g) setGoodsReceipts(g);
    return g || [];
  }, [hasPerm]);

  const loadQCs = useCallback(async () => {
    if (!hasPerm('qc:read')) return [];
    const q = await safeGet('/quality-inspections?limit=500');
    if (q) setQualityInspections(q);
    return q || [];
  }, [hasPerm]);

  const loadInvoices = useCallback(async () => {
    if (!hasPerm('invoice:read')) return [];
    const v = await safeGet('/vendor-invoices?limit=500');
    if (v) setVendorInvoices(v);
    return v || [];
  }, [hasPerm]);

  const loadProcurementOverview = useCallback(async () => {
    if (!hasPerm('dashboard:read')) return;
    const [kpis, suggestions] = await Promise.all([
      safeGet('/procurement/kpis'),
      safeGet('/procurement/reorder-suggestions'),
    ]);
    if (kpis) setProcKPIs(kpis);
    if (suggestions) setReorderSuggestions(suggestions);
  }, [hasPerm]);

  const loadProcurementData = useCallback(async () => {
    await Promise.all([
      loadSuppliers(),
      loadPRs(),
      loadRFQs(),
      loadQuotations(),
      loadPOs(),
      loadGRNs(),
      loadQCs(),
      loadInvoices(),
      loadProcurementOverview(),
    ]);
  }, [loadSuppliers, loadPRs, loadRFQs, loadQuotations, loadPOs, loadGRNs, loadQCs, loadInvoices, loadProcurementOverview]);

  const init = useCallback(async () => {
    setLoading(true);
    try {
      await loadReferenceData();
      await Promise.all([loadInventory(), loadLogs({ action: '', search: '' }), loadProcurementData()]);
      // Refresh /auth/me after first business request so Visitor sandbox banner populates immediately.
      await refreshMe();
    } finally {
      setLoading(false);
    }
  }, [loadReferenceData, loadInventory, loadLogs, loadProcurementData, refreshMe]);

  const triggerSeed = useCallback(async (clean) => {
    const result = await api(`/search/seed?clean=${clean}`, { method: 'POST' });
    await loadReferenceData();
    await Promise.all([loadInventory(), loadLogs()]);
    return result;
  }, [loadReferenceData, loadInventory, loadLogs]);

  const value = {
    products, manufacturers, units, warehouses, locations,
    inventory, logs,
    suppliers, purchaseRequisitions, rfqs, quotations,
    purchaseOrders, goodsReceipts, qualityInspections, vendorInvoices,
    procKPIs, reorderSuggestions,
    loading,
    loadReferenceData, loadInventory, loadLogs,
    loadSuppliers, loadPRs, loadRFQs, loadQuotations, loadPOs,
    loadGRNs, loadQCs, loadInvoices, loadProcurementOverview,
    loadProcurementData, init, triggerSeed,
  };

  return <AppDataCtx.Provider value={value}>{children}</AppDataCtx.Provider>;
}

export function useAppData() {
  return useContext(AppDataCtx);
}
