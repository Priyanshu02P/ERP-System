"""
Seeds demo procurement data from `procurement_seed_data.json`:

    Suppliers -> PRs -> RFQs -> Vendor Quotations -> POs -> GRNs -> QC -> Vendor Invoices

The fixture covers every lifecycle state (draft, pending approval, rejected,
sent, responses received, selected/expired quotes, partial/complete receipts,
QC accept/deviation, invoice mismatch/paid ...) so every procurement screen has
something to show. Dates in the JSON are relative to "today", and document
numbers follow the services' `PREFIX-<year>-<5 digits>` format, so documents
created later through the API continue the sequence without collisions.

Rows are inserted directly (not via the services) so the demo history can have
past dates and finished states; totals, variances, match reports and the
Inventory created by accepted QC lines are computed here the same way the
services compute them.
"""

import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from sqlalchemy.orm import Session

from app.analytics.insights.models import (
    MlDemandForecast, MlPoRisk, MlPriceAnomaly, MlReplenishment, MlSpendForecast, MlSupplierRisk,
)
from app.analytics.model_registry.models import MlModelRun
from app.maintenance.work_order.models import MaintenanceWorkOrder
from app.master_data.manufacturer.models import Manufacturer
from app.master_data.product.models import Product
from app.procurement.purchase_order.models import PurchaseOrder, PurchaseOrderItem
from app.procurement.requisition.models import PurchaseRequisition, PurchaseRequisitionItem
from app.procurement.rfq.models import RFQ, RFQItem, RFQSupplier
from app.procurement.supplier.models import Supplier
from app.procurement.vendor_invoice.models import VendorInvoice, VendorInvoiceItem
from app.procurement.vendor_invoice.service import QUANTITY_TOLERANCE_PCT, RATE_TOLERANCE_PCT
from app.procurement.vendor_quotation.models import QuotationItem, VendorQuotation
from app.quality.inspection.models import QualityInspection, QualityInspectionItem
from app.quality.weld_screening.models import WeldImage, WeldPrediction, WeldReview, WeldScreening
from app.shared.enums import (
    GRNStatus, InventoryStatus, InvoiceStatus, POLineStatus, POStatus, PRPriority, PRStatus,
    QCDisposition, QCItemDisposition, QuotationStatus, RFQResponseStatus, RFQStatus,
    SendChannel, SourceChannel, SupplierCategory,
)
from app.wms.goods_receipt.models import GoodsReceipt, GoodsReceiptItem
from app.wms.inventory.models import Inventory
from app.wms.warehouse_structure.models.location import Location

PROCUREMENT_SEED_PATH = Path(__file__).resolve().parent / "procurement_seed_data.json"


def _load() -> dict[str, Any]:
    with open(PROCUREMENT_SEED_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def clear_procurement_data(db: Session) -> None:
    """Delete the whole procurement chain (and rows that point into it), children first."""
    # Rows elsewhere that reference procurement documents
    db.query(MaintenanceWorkOrder).filter(MaintenanceWorkOrder.parts_pr_id.isnot(None)).update(
        {MaintenanceWorkOrder.parts_pr_id: None}, synchronize_session=False
    )
    # ML pack output (also wipes loaded runs so the pack is re-loaded instead of skipped as idempotent)
    for model in (MlPriceAnomaly, MlPoRisk, MlSupplierRisk, MlSpendForecast, MlDemandForecast, MlReplenishment,
                  WeldReview, WeldPrediction, WeldScreening, WeldImage, MlModelRun):
        db.query(model).delete(synchronize_session=False)

    for model in (
        QualityInspectionItem, QualityInspection,
        VendorInvoiceItem, VendorInvoice,
        GoodsReceiptItem, GoodsReceipt,
        PurchaseOrderItem, PurchaseOrder,
        QuotationItem, VendorQuotation,
        RFQSupplier, RFQItem, RFQ,
        PurchaseRequisitionItem, PurchaseRequisition,
    ):
        db.query(model).delete(synchronize_session=False)

    db.query(Product).update({Product.preferred_supplier_id: None}, synchronize_session=False)
    db.query(Supplier).delete(synchronize_session=False)
    db.flush()


def seed_procurement_data(db: Session) -> dict:
    if db.query(PurchaseRequisition).first() is not None or db.query(PurchaseOrder).first() is not None:
        return {"status": "skipped", "message": "Procurement records already exist."}

    data = _load()
    year = date.today().year
    today = date.today()
    now = datetime.now(timezone.utc)

    def d(offset_days: Optional[int]) -> Optional[date]:
        return None if offset_days is None else today + timedelta(days=offset_days)

    def ago(age_days: Optional[float]) -> Optional[datetime]:
        return None if age_days is None else now - timedelta(days=age_days)

    def stamp(obj, age_days: float) -> None:
        obj.created_at = ago(age_days)
        obj.updated_at = ago(max(age_days - 0.5, 0))

    def number(prefix: str, idx: int) -> str:
        return f"{prefix}-{year}-{idx + 1:05d}"

    products = {p.code: p for p in db.query(Product).all()}
    manufacturers = {m.code: m for m in db.query(Manufacturer).all()}
    locations = {l.location_code: l for l in db.query(Location).all()}

    # ---------------- Extra demo products (weld items + spare parts the ML pack refers to) ----------------
    from app.master_data.unit.models import Unit
    from app.shared.enums import ProductType
    units = {u.code: u for u in db.query(Unit).all()}
    for p in data.get("products", []):
        if p["code"] not in products and p["unit_code"] in units:
            prod = Product(
                code=p["code"], name=p["name"], description=p.get("description"),
                product_type=ProductType(p["product_type"]), part_number=p.get("part_number"),
                unit_id=units[p["unit_code"]].id, is_active=True,
            )
            db.add(prod)
            products[p["code"]] = prod
    db.flush()

    # ---------------- Suppliers ----------------
    suppliers: dict[str, Supplier] = {}
    for s in data["suppliers"]:
        mfg = manufacturers.get(s.get("manufacturer_code"))
        sup = db.query(Supplier).filter(Supplier.code == s["code"]).first()
        if sup is None:
            sup = Supplier(
                code=s["code"], name=s["name"], gstin=s.get("gstin"), address=s.get("address"),
                contact_person=s.get("contact_person"), phone=s.get("phone"), email=s.get("email"),
                category=SupplierCategory(s["category"]),
                default_payment_terms=s.get("default_payment_terms"),
                manufacturer_id=mfg.id if mfg else None, is_active=True,
            )
            db.add(sup)
        suppliers[s["code"]] = sup
    db.flush()
    for prod_code, sup_code in data.get("preferred_suppliers", {}).items():
        if prod_code in products:
            products[prod_code].preferred_supplier_id = suppliers[sup_code].id

    # ---------------- Purchase requisitions ----------------
    prs: dict[str, PurchaseRequisition] = {}
    for i, r in enumerate(data["requisitions"]):
        pr = PurchaseRequisition(
            pr_number=number("PR", i), status=PRStatus(r["status"]), priority=PRPriority(r["priority"]),
            department=r["department"], raised_by=r["raised_by"], required_by_date=d(r["required_by_offset"]),
            reason=r.get("reason"), linked_sales_order=r.get("linked_sales_order"),
            source=SourceChannel(r.get("source", "MANUAL")),
            approved_by=r.get("approved_by"), approved_at=ago(r.get("approved_age_days")),
            rejected_by=r.get("rejected_by"), rejected_at=ago(r.get("rejected_age_days")),
            rejection_reason=r.get("rejection_reason"),
        )
        stamp(pr, r["age_days"])
        for it in r["items"]:
            pr.items.append(PurchaseRequisitionItem(
                product_id=products[it["product_code"]].id, quantity=it["quantity"],
                current_stock_snapshot=it.get("current_stock_snapshot"), notes=it.get("notes"),
            ))
        db.add(pr)
        prs[r["key"]] = pr
    db.flush()

    # ---------------- RFQs ----------------
    rfqs: dict[str, RFQ] = {}
    for i, r in enumerate(data["rfqs"]):
        rfq = RFQ(
            rfq_number=number("RFQ", i), pr_id=prs[r["pr"]].id if r.get("pr") else None,
            status=RFQStatus(r["status"]), due_date=d(r["due_offset"]),
            delivery_location=r.get("delivery_location"),
        )
        stamp(rfq, r["age_days"])
        for it in r["items"]:
            rfq.items.append(RFQItem(
                product_id=products[it["product_code"]].id, quantity=it["quantity"],
                required_delivery_date=d(it.get("delivery_offset")),
            ))
        for s in r["suppliers"]:
            rfq.suppliers.append(RFQSupplier(
                supplier_id=suppliers[s["supplier_code"]].id, sent_at=ago(r["age_days"] - 0.1),
                sent_channel=SendChannel(s["channel"]), response_status=RFQResponseStatus(s["response_status"]),
            ))
        db.add(rfq)
        rfqs[r["key"]] = rfq
    db.flush()

    # ---------------- Vendor quotations ----------------
    quotations: dict[str, VendorQuotation] = {}
    for q in data["quotations"]:
        vq = VendorQuotation(
            rfq_id=rfqs[q["rfq"]].id if q.get("rfq") else None, supplier_id=suppliers[q["supplier_code"]].id,
            vendor_quotation_no=q.get("vendor_quotation_no"), quotation_date=today - timedelta(days=q["age_days"]),
            validity_date=d(q.get("validity_offset")), payment_terms=q.get("payment_terms"),
            delivery_lead_time_days=q.get("lead_time_days"), status=QuotationStatus(q["status"]),
            source=SourceChannel(q.get("source", "MANUAL")), source_confidence=q.get("source_confidence"),
            raw_document_url=q.get("raw_document_url"),
            reviewed_by=q.get("reviewed_by"), reviewed_at=ago(q.get("reviewed_age_days")),
            rejected_by=q.get("rejected_by"), rejected_at=ago(q.get("rejected_age_days")),
            rejection_reason=q.get("rejection_reason"),
        )
        stamp(vq, q["age_days"])
        for it in q["items"]:
            vq.items.append(QuotationItem(
                product_id=products[it["product_code"]].id, raw_description=it["raw_description"],
                quantity=it["quantity"], rate=it["rate"], gst_rate=it.get("gst_rate"),
                amount=round(it["quantity"] * it["rate"], 2), match_confidence=it.get("match_confidence"),
            ))
        db.add(vq)
        quotations[q["key"]] = vq
    db.flush()

    # ---------------- Purchase orders ----------------
    pos: dict[str, PurchaseOrder] = {}
    for i, p in enumerate(data["purchase_orders"]):
        po = PurchaseOrder(
            po_number=number("PO", i), quotation_id=quotations[p["quotation"]].id if p.get("quotation") else None,
            pr_id=prs[p["pr"]].id if p.get("pr") else None, supplier_id=suppliers[p["supplier_code"]].id,
            status=POStatus(p["status"]), order_date=today - timedelta(days=p["age_days"]),
            expected_delivery_date=d(p.get("expected_offset")), payment_terms=p.get("payment_terms"),
            created_by=p.get("created_by"),
            approved_by=p.get("approved_by"), approved_at=ago(p.get("approved_age_days")),
            cancelled_by=p.get("cancelled_by"), cancelled_at=ago(p.get("cancelled_age_days")),
            cancellation_reason=p.get("cancellation_reason"),
        )
        stamp(po, p["age_days"])
        subtotal = gst = 0.0
        for it in p["items"]:
            amount = round(it["quantity"] * it["rate"], 2)
            subtotal += amount
            gst += amount * (it.get("gst_rate") or 0) / 100
            po.items.append(PurchaseOrderItem(
                product_id=products[it["product_code"]].id, quantity=it["quantity"], rate=it["rate"],
                gst_rate=it.get("gst_rate"), amount=amount, received_quantity=0, line_status=POLineStatus.PENDING,
            ))
        po.subtotal, po.gst_amount = round(subtotal, 2), round(gst, 2)
        po.total_amount = round(po.subtotal + po.gst_amount, 2)
        db.add(po)
        pos[p["key"]] = po
    db.flush()

    # ---------------- Goods receipts (also drives PO line received qty) ----------------
    grns: dict[str, GoodsReceipt] = {}
    grn_items: dict[str, list[GoodsReceiptItem]] = {}
    for i, g in enumerate(data["goods_receipts"]):
        po = pos[g["po"]]
        grn = GoodsReceipt(
            grn_number=number("GRN", i), po_id=po.id, vendor_invoice_ref=g.get("vendor_invoice_ref"),
            vehicle_number=g.get("vehicle_number"), received_by=g["received_by"], received_at=ago(g["age_days"]),
            status=GRNStatus(g["status"]), overall_condition=g.get("overall_condition"),
        )
        stamp(grn, g["age_days"])
        items = []
        for it in g["items"]:
            po_item = po.items[it["po_item"]]
            outstanding = float(po_item.quantity) - float(po_item.received_quantity)
            gi = GoodsReceiptItem(
                po_item_id=po_item.id, received_quantity=it["received_quantity"],
                variance_quantity=round(it["received_quantity"] - outstanding, 3),
                vendor_batch_number=it.get("vendor_batch_number"),
                manufacturing_date=today - timedelta(days=it["manufacturing_age_days"]) if it.get("manufacturing_age_days") is not None else None,
                remarks=it.get("remarks"),
            )
            po_item.received_quantity = float(po_item.received_quantity) + it["received_quantity"]
            po_item.line_status = (
                POLineStatus.COMPLETE if float(po_item.received_quantity) >= float(po_item.quantity)
                else POLineStatus.PARTIAL
            )
            grn.items.append(gi)
            items.append(gi)
        db.add(grn)
        grns[g["key"]] = grn
        grn_items[g["key"]] = items
    db.flush()

    # ---------------- Quality inspections (+ Inventory for accepted stock) ----------------
    inventory_created = 0
    for i, c in enumerate(data["inspections"]):
        grn = grns[c["grn"]]
        qc = QualityInspection(
            qc_number=number("QC", i), grn_id=grn.id, inspector=c["inspector"], inspected_at=ago(c["age_days"]),
            overall_disposition=QCDisposition(c["overall_disposition"]),
            deviation_approved_by=c.get("deviation_approved_by"),
            deviation_approved_at=ago(c.get("deviation_approved_age_days")),
        )
        stamp(qc, c["age_days"])
        for it in c["items"]:
            gi = grn_items[c["grn"]][it["grn_item"]]
            disposition = QCItemDisposition(it["disposition"])
            location = locations.get(it.get("putaway_location_code"))
            mfg = manufacturers.get(it.get("manufacturer_code"))
            qi = QualityInspectionItem(
                grn_item_id=gi.id, parameter_results=it.get("parameter_results"), disposition=disposition,
                accepted_quantity=it["accepted_quantity"], rejected_quantity=it["rejected_quantity"],
                putaway_location_id=location.id if location else None, manufacturer_id=mfg.id if mfg else None,
            )
            stock_released = disposition == QCItemDisposition.ACCEPT or (
                disposition == QCItemDisposition.DEVIATION and c.get("deviation_approved_by")
            )
            if stock_released and it["accepted_quantity"] > 0 and location and mfg:
                po_item = gi.po_item if gi.po_item is not None else db.get(PurchaseOrderItem, gi.po_item_id)
                inv = Inventory(
                    product_id=po_item.product_id, manufacturer_id=mfg.id, location_id=location.id,
                    batch_number=gi.vendor_batch_number or f"GRN-{grn.grn_number}",
                    manufacturing_date=gi.manufacturing_date or today, quantity=it["accepted_quantity"],
                    reserved_quantity=0, status=InventoryStatus.OK,
                )
                db.add(inv)
                db.flush()
                qi.inventory_id = inv.id
                inventory_created += 1
            qc.items.append(qi)
        db.add(qc)
    db.flush()

    # ---------------- Vendor invoices ----------------
    for inv_def in data["invoices"]:
        po = pos[inv_def["po"]]
        grn = grns.get(inv_def["grn"]) if inv_def.get("grn") else None
        invoice = VendorInvoice(
            vendor_invoice_no=inv_def.get("vendor_invoice_no"), supplier_id=suppliers[inv_def["supplier_code"]].id,
            po_id=po.id, grn_id=grn.id if grn else None, invoice_date=today - timedelta(days=inv_def["age_days"]),
            status=InvoiceStatus(inv_def["status"]), source=SourceChannel(inv_def.get("source", "MANUAL")),
            source_confidence=inv_def.get("source_confidence"), raw_document_url=inv_def.get("raw_document_url"),
            matched_by=inv_def.get("matched_by"), matched_at=ago(inv_def.get("matched_age_days")),
            approved_by=inv_def.get("approved_by"), approved_at=ago(inv_def.get("approved_age_days")),
            paid_by=inv_def.get("paid_by"), paid_at=ago(inv_def.get("paid_age_days")),
        )
        stamp(invoice, inv_def["age_days"])
        subtotal = gst = 0.0
        built = []
        for it in inv_def["items"]:
            po_item = po.items[it["po_item"]]
            amount = round(it["quantity"] * it["rate"], 2)
            subtotal += amount
            gst += amount * (it.get("gst_rate") or 0) / 100
            row = VendorInvoiceItem(
                po_item_id=po_item.id, description=it["description"], quantity=it["quantity"], rate=it["rate"],
                gst_rate=it.get("gst_rate"), amount=amount, match_confidence=it.get("match_confidence"),
            )
            invoice.items.append(row)
            built.append((row, po_item))
        invoice.subtotal, invoice.gst_amount = round(subtotal, 2), round(gst, 2)
        invoice.total_amount = round(invoice.subtotal + invoice.gst_amount, 2)
        db.add(invoice)
        db.flush()

        if invoice.status in (InvoiceStatus.MATCHED, InvoiceStatus.MISMATCH,
                              InvoiceStatus.APPROVED_FOR_PAYMENT, InvoiceStatus.PAID) and grn is not None:
            invoice.match_report = _match_report(invoice, built, grn_items[inv_def["grn"]], po)
        db.add(invoice)
    db.flush()

    return {
        "suppliers": len(suppliers), "requisitions": len(prs), "rfqs": len(rfqs),
        "quotations": len(quotations), "purchase_orders": len(pos), "goods_receipts": len(grns),
        "quality_inspections": len(data["inspections"]), "vendor_invoices": len(data["invoices"]),
        "inventory_rows_from_qc": inventory_created,
    }


def _pct_diff(actual: float, expected: float) -> float:
    if expected == 0:
        return 0.0 if actual == 0 else 100.0
    return round(abs(actual - expected) / abs(expected) * 100, 2)


def _match_report(invoice, built, grn_item_rows, po) -> dict:
    """Same structure VendorInvoiceService.match() writes."""
    by_po_item = {gi.po_item_id: gi for gi in grn_item_rows}
    lines, all_ok = [], True
    for row, po_item in built:
        gi = by_po_item.get(po_item.id)
        if gi is None:
            lines.append({"invoice_item_id": row.id, "po_item_id": po_item.id, "ok": False,
                          "reason": "No line for this PO item on the linked GRN"})
            all_ok = False
            continue
        q_diff = _pct_diff(float(row.quantity), float(gi.received_quantity))
        r_diff = _pct_diff(float(row.rate), float(po_item.rate))
        ok = q_diff <= QUANTITY_TOLERANCE_PCT and r_diff <= RATE_TOLERANCE_PCT
        all_ok = all_ok and ok
        lines.append({
            "invoice_item_id": row.id, "po_item_id": po_item.id, "ok": ok,
            "invoice_quantity": float(row.quantity), "grn_received_quantity": float(gi.received_quantity),
            "quantity_diff_pct": q_diff, "invoice_rate": float(row.rate), "po_rate": float(po_item.rate),
            "rate_diff_pct": r_diff,
        })
    header_diff = _pct_diff(float(invoice.total_amount), float(po.total_amount))
    header_ok = header_diff <= QUANTITY_TOLERANCE_PCT
    return {
        "tolerance_pct": {"quantity": QUANTITY_TOLERANCE_PCT, "rate": RATE_TOLERANCE_PCT},
        "lines": lines,
        "header": {"invoice_total_amount": float(invoice.total_amount), "po_total_amount": float(po.total_amount),
                   "diff_pct": header_diff, "ok": header_ok},
        "result": "MATCHED" if (all_ok and header_ok) else "MISMATCH",
    }
