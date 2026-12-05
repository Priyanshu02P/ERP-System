# RBAC Role × Permission Matrix

Generated from `backend/app/shared/security/policy.py` (10 roles, 71 permissions).

Columns: `ADM` = ADMIN, `MGR` = PURCHASE_MANAGER, `OFF` = PURCHASE_OFFICER, `WH` = WAREHOUSE, `QCI` = QC_INSPECTOR, `QCS` = QC_SUPERVISOR, `REQ` = REQUESTER, `ME` = MAINTENANCE_ENGINEER, `MS` = MAINTENANCE_SUPERVISOR, `VIS` = VISITOR.

| Permission | ADM | MGR | OFF | WH | QCI | QCS | REQ | ME | MS | VIS | VIS excl. |
|---|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|:-:|
| masterdata:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | |
| masterdata:write | ✓ | ✓ | | | | | | | | ✓ | |
| masterdata:delete | ✓ | | | | | | | | | ✓ | |
| supplier:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | | | ✓ | |
| supplier:write | ✓ | ✓ | ✓ | | | | | | | ✓ | |
| supplier:delete | ✓ | | | | | | | | | ✓ | |
| warehouse:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | ✓ | ✓ | ✓ | |
| warehouse:write | ✓ | | | ✓ | | | | | | ✓ | |
| warehouse:delete | ✓ | | | | | | | | | ✓ | |
| inventory:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | |
| inventory:receive | ✓ | | | ✓ | | | | | | ✓ | |
| inventory:edit | ✓ | | | ✓ | | | | | | ✓ | |
| inventory:issue | ✓ | | | ✓ | | | | | | ✓ | |
| inventory:move | ✓ | | | ✓ | | | | | | ✓ | |
| inventory:reserve | ✓ | | | ✓ | | | | | | ✓ | |
| inventory:adjust | ✓ | | | ✓ | | | | | | ✓ | |
| inventory:status | ✓ | | | ✓ | | ✓ | | | | ✓ | |
| inventory:delete | ✓ | | | | | | | | | ✓ | |
| pr:read | ✓ | ✓ | ✓ | | | | own | own | own | ✓ | |
| pr:create | ✓ | ✓ | ✓ | | | | ✓ | ✓ | ✓ | ✓ | |
| pr:edit | ✓ | ✓ | ✓ | | | | own | | | ✓ | |
| pr:submit | ✓ | ✓ | ✓ | | | | own | | | ✓ | |
| pr:approve | ✓ | ✓ | | | | | | | | ✓ | |
| pr:reject | ✓ | ✓ | | | | | | | | ✓ | |
| pr:delete | ✓ | ✓ | | | | | own | | | ✓ | |
| rfq:read | ✓ | ✓ | ✓ | | | | | | | ✓ | |
| rfq:write | ✓ | | ✓ | | | | | | | ✓ | |
| rfq:send | ✓ | | ✓ | | | | | | | ✓ | |
| rfq:close | ✓ | ✓ | ✓ | | | | | | | ✓ | |
| quotation:read | ✓ | ✓ | ✓ | | | | | | | ✓ | |
| quotation:write | ✓ | | ✓ | | | | | | | ✓ | |
| quotation:ingest | ✓ | | | | | | | | | | ✗ |
| quotation:review | ✓ | ✓ | ✓ | | | | | | | ✓ | |
| quotation:select | ✓ | ✓ | | | | | | | | ✓ | |
| quotation:reject | ✓ | ✓ | | | | | | | | ✓ | |
| po:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | | | ✓ | |
| po:write | ✓ | | ✓ | | | | | | | ✓ | |
| po:send | ✓ | ✓ | | | | | | | | ✓ | |
| po:confirm | ✓ | ✓ | ✓ | | | | | | | ✓ | |
| po:cancel | ✓ | ✓ | | | | | | | | ✓ | |
| grn:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | | | ✓ | |
| grn:create | ✓ | | | ✓ | | | | | | ✓ | |
| grn:close | ✓ | | ✓ | | | | | | | ✓ | |
| qc:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | | | ✓ | |
| qc:create | ✓ | | | | ✓ | ✓ | | | | ✓ | |
| qc:approve_deviation | ✓ | | | | | ✓ | | | | ✓ | |
| qcai:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | | | ✓ | |
| qcai:ingest | ✓ | | | | | | | | | | ✗ |
| qcai:review | ✓ | | | | ✓ | ✓ | | | | ✓ | |
| invoice:read | ✓ | ✓ | ✓ | | | | | | | ✓ | |
| invoice:write | ✓ | | ✓ | | | | | | | ✓ | |
| invoice:ingest | ✓ | | | | | | | | | | ✗ |
| invoice:match | ✓ | ✓ | ✓ | | | | | | | ✓ | |
| invoice:approve_payment | ✓ | ✓ | | | | | | | | ✓ | |
| invoice:mark_paid | ✓ | ✓ | | | | | | | | ✓ | |
| machine:read | ✓ | | | ✓ | | | | ✓ | ✓ | ✓ | |
| machine:write | ✓ | | | | | | | | ✓ | ✓ | |
| maint:read | ✓ | | | ✓ | | | | ✓ | ✓ | ✓ | |
| maint:ack | ✓ | | | | | | | ✓ | ✓ | ✓ | |
| maint:wo_write | ✓ | | | | | | | ✓ | ✓ | ✓ | |
| maint:dismiss | ✓ | | | | | | | | ✓ | ✓ | |
| insight:read | ✓ | ✓ | ✓ | ✓ | | | | | | ✓ | |
| insight:ingest | ✓ | | | | | | | | | | ✗ |
| dashboard:read | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | | ✓ | ✓ | ✓ | |
| audit:read | ✓ | ✓ | | | | | | | | | ✗ |
| audit:read_own | ✓ | | | | | | | | | ✓ | |
| platform:seed | ✓ | | | | | | | | | | ✗ |
| user:manage | ✓ | | | | | | | | | | ✗ |
| session:manage | ✓ | | | | | | | | | | ✗ |
| apikey:manage | ✓ | | | | | | | | | | ✗ |
| sandbox:manage | ✓ | | | | | | | | | | ✗ |
