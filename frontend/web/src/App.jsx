import { useEffect, useRef, useState } from 'react';
import Sidebar from './components/Sidebar';
import ActionModal from './components/ActionModal';
import DetailModal from './components/DetailModal';
import SandboxBanner from './components/SandboxBanner';
import { AuthProvider, useAuth } from './state/AuthContext';
import { AppDataProvider, useAppData } from './state/AppDataContext';
import { ToastProvider } from './state/ToastContext';
import { OverlayProvider } from './state/OverlayContext';

import Login, { ForcePasswordChangeModal } from './pages/Login';
import AdminIAM from './pages/AdminIAM';
import Dashboard from './pages/Dashboard';
import Inventory from './pages/Inventory';
import Products from './pages/Products';
import Logs from './pages/Logs';
import ProcurementOverview from './pages/ProcurementOverview';
import Requisitions from './pages/Requisitions';
import RFQs from './pages/RFQs';
import Quotations from './pages/Quotations';
import PurchaseOrders from './pages/PurchaseOrders';
import GoodsReceipts from './pages/GoodsReceipts';
import QualityInspections from './pages/QualityInspections';
import WeldScreening from './pages/WeldScreening';
import VendorInvoices from './pages/VendorInvoices';
import PriceAnomalies from './pages/PriceAnomalies';
import Suppliers from './pages/Suppliers';
import Machines from './pages/Machines';
import MaintenanceAlerts from './pages/MaintenanceAlerts';
import WorkOrders from './pages/WorkOrders';
import ModelDocs from './pages/ModelDocs';

function AuthenticatedShell() {
  const { user, hasPerm } = useAuth();
  const { init, loading, loadForPage, setActivePage } = useAppData();
  const [page, setPage] = useState('dashboard');
  const [navParams, setNavParams] = useState(null);
  const [pwModalOpen, setPwModalOpen] = useState(false);
  const [ready, setReady] = useState(false);
  const inventoryRef = useRef(null);

  // Shared reference data + the current page, once per logged-in user.
  useEffect(() => {
    if (user && !user.must_change_password) {
      init().then(() => setReady(true));
    }
  }, [user?.user_id, user?.must_change_password, init]);

  // Fetch only the data the open page needs (deduped + 30s freshness window).
  useEffect(() => {
    setActivePage(page);
    if (ready) loadForPage(page);
  }, [page, ready, loadForPage, setActivePage]);

  // If user lacks inventory:read (e.g. a role without dashboard access), land on requisitions or model-docs
  useEffect(() => {
    if (user && page === 'dashboard' && !hasPerm('inventory:read')) {
      setPage(hasPerm('pr:read') ? 'requisitions' : 'model-docs');
    }
  }, [user, page, hasPerm]);

  const navigate = (id, params) => {
    setPage(id);
    setNavParams(params || null);
  };

  if (user?.must_change_password) {
    return <ForcePasswordChangeModal required />;
  }

  if (loading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', color: 'var(--text-muted)', fontFamily: 'var(--font-display)' }}>
        Loading inventory system…
      </div>
    );
  }

  return (
    <div className="app-shell">
      <Sidebar page={page} onNavigate={navigate} onOpenChangePassword={() => setPwModalOpen(true)} />
      <main className="main">
        <SandboxBanner />
        {page === 'dashboard' && <Dashboard onNavigate={navigate} onOpenReceive={() => inventoryRef.current?.openReceive()} />}
        {page === 'inventory' && <Inventory ref={inventoryRef} onNavigate={navigate} navParams={navParams} />}
        {page === 'products' && <Products />}
        {page === 'logs' && <Logs />}
        {page === 'proc-overview' && <ProcurementOverview onNavigate={navigate} />}
        {page === 'requisitions' && <Requisitions onNavigate={navigate} />}
        {page === 'rfqs' && <RFQs onNavigate={navigate} navParams={navParams} />}
        {page === 'quotations' && <Quotations onNavigate={navigate} navParams={navParams} />}
        {page === 'purchase-orders' && <PurchaseOrders onNavigate={navigate} navParams={navParams} />}
        {page === 'goods-receipts' && <GoodsReceipts onNavigate={navigate} navParams={navParams} />}
        {page === 'quality-inspections' && <QualityInspections onNavigate={navigate} navParams={navParams} />}
        {page === 'weld-screening' && <WeldScreening onNavigate={navigate} navParams={navParams} />}
        {page === 'vendor-invoices' && <VendorInvoices onNavigate={navigate} navParams={navParams} />}
        {page === 'price-anomalies' && <PriceAnomalies onNavigate={navigate} />}
        {page === 'suppliers' && <Suppliers onNavigate={navigate} />}
        {page === 'machines' && <Machines onNavigate={navigate} />}
        {page === 'maint-alerts' && <MaintenanceAlerts onNavigate={navigate} />}
        {page === 'maint-work-orders' && <WorkOrders onNavigate={navigate} />}
        {page === 'model-docs' && <ModelDocs onNavigate={navigate} navParams={navParams} />}
        {page === 'admin-iam' && <AdminIAM />}
      </main>
      <ActionModal />
      <DetailModal />
      {pwModalOpen && <ForcePasswordChangeModal onClose={() => setPwModalOpen(false)} />}
    </div>
  );
}

function RootRouter() {
  const { user, authLoading } = useAuth();

  if (authLoading) {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', height: '100vh', color: 'var(--text-muted)', fontFamily: 'var(--font-display)' }}>
        Checking session…
      </div>
    );
  }

  if (!user) {
    return <Login />;
  }

  return <AuthenticatedShell />;
}

export default function App() {
  return (
    <AuthProvider>
      <ToastProvider>
        <AppDataProvider>
          <OverlayProvider>
            <RootRouter />
          </OverlayProvider>
        </AppDataProvider>
      </ToastProvider>
    </AuthProvider>
  );
}
