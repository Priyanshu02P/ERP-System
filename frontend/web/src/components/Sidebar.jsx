import { useAuth } from '../state/AuthContext';

const WORKSPACE_ITEMS = [
  { id: 'dashboard', icon: '◈', label: 'Dashboard', perm: 'inventory:read' },
  { id: 'inventory', icon: '▦', label: 'Inventory', perm: 'inventory:read' },
  { id: 'products', icon: '◫', label: 'Products', perm: 'masterdata:read' },
  { id: 'logs', icon: '☰', label: 'Activity Logs', anyPerms: ['audit:read', 'audit:read_own'] },
];

const PROCUREMENT_ITEMS = [
  { id: 'proc-overview', icon: '⌘', label: 'Overview', perm: 'dashboard:read' },
  { id: 'requisitions', icon: '✎', label: 'Requisitions', perm: 'pr:read' },
  { id: 'rfqs', icon: '⇄', label: 'RFQs', perm: 'rfq:read' },
  { id: 'quotations', icon: '❖', label: 'Quotations', perm: 'quotation:read' },
  { id: 'purchase-orders', icon: '⎘', label: 'Purchase Orders', perm: 'po:read' },
  { id: 'goods-receipts', icon: '⇩', label: 'Goods Receipts', perm: 'grn:read' },
  { id: 'quality-inspections', icon: '✓', label: 'Quality Checks', perm: 'qc:read' },
  { id: 'weld-screening', icon: '◎', label: 'Weld Screening', perm: 'qcai:read' },
  { id: 'vendor-invoices', icon: '▤', label: 'Vendor Invoices', perm: 'invoice:read' },
  { id: 'price-anomalies', icon: '⚠', label: 'Price Anomalies', allPerms: ['insight:read', 'po:read'] },
  { id: 'suppliers', icon: '⚑', label: 'Suppliers', perm: 'supplier:read' },
];

const MAINTENANCE_ITEMS = [
  { id: 'machines', icon: '⚙', label: 'Machines', perm: 'machine:read' },
  { id: 'maint-alerts', icon: '⚡', label: 'Alerts', perm: 'maint:read' },
  { id: 'maint-work-orders', icon: '⚒', label: 'Work Orders', perm: 'maint:read' },
];

const INTELLIGENCE_ITEMS = [
  { id: 'model-docs', icon: '✦', label: 'Model Docs' },
];

const ADMIN_ITEMS = [
  { id: 'admin-iam', icon: '⛨', label: 'Users & Security', anyPerms: ['user:manage', 'session:manage', 'apikey:manage', 'sandbox:manage'] },
];

export default function Sidebar({ page, onNavigate, onOpenChangePassword }) {
  const { user, hasPerm, hasAnyPerm, logout } = useAuth();

  const isVisible = (item) => {
    if (item.perm) return hasPerm(item.perm);
    if (item.anyPerms) return hasAnyPerm(...item.anyPerms);
    if (item.allPerms) return item.allPerms.every(p => hasPerm(p));
    return true;
  };

  const NavGroup = ({ label, items }) => {
    const visible = items.filter(isVisible);
    if (!visible.length) return null;
    return (
      <>
        <div className="nav-group-label">{label}</div>
        <nav className="nav-menu">
          {visible.map(item => (
            <a
              key={item.id}
              className={`nav-item${page === item.id ? ' active' : ''}`}
              onClick={() => onNavigate(item.id)}
            >
              <span className="nav-icon">{item.icon}</span>
              <span>{item.label}</span>
            </a>
          ))}
        </nav>
      </>
    );
  };

  return (
    <aside className="sidebar">
      <div className="brand">
        <div className="brand-mark">IMS</div>
        <div className="brand-text">
          <span className="brand-title">Inventory Control</span>
          <span className="brand-sub">WAREHOUSE OPS</span>
        </div>
      </div>

      <NavGroup label="Workspace" items={WORKSPACE_ITEMS} />
      <NavGroup label="Procurement" items={PROCUREMENT_ITEMS} />
      <NavGroup label="Maintenance" items={MAINTENANCE_ITEMS} />
      <NavGroup label="Intelligence" items={INTELLIGENCE_ITEMS} />
      <NavGroup label="Administration" items={ADMIN_ITEMS} />

      <div className="sidebar-foot">
        {user && (
          <div className="sidebar-user">
            <div className="sidebar-user-name">{user.display_name}</div>
            <div className="sidebar-user-roles mono">{(user.roles || []).join(', ')}</div>
          </div>
        )}
        <a className="nav-item" onClick={onOpenChangePassword}>
          <span className="nav-icon">⚿</span><span>Change password</span>
        </a>
        <a className="nav-item" onClick={logout}>
          <span className="nav-icon">⎋</span><span>Sign out</span>
        </a>
      </div>
    </aside>
  );
}
