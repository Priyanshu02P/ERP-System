from datetime import datetime
from typing import Any, List, Optional, TYPE_CHECKING

from sqlalchemy import Boolean, DateTime, Enum as SAEnum, Float, ForeignKey, Integer, JSON, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.connection import Base
from app.shared.enums import AnomalyDisposition, PredictionSource, ReliabilityGrade, RiskBand
from app.shared.mixins import IDMixin, TimestampMixin

if TYPE_CHECKING:
    from app.master_data.product.models import Product
    from app.procurement.purchase_order.models import PurchaseOrder, PurchaseOrderItem
    from app.procurement.supplier.models import Supplier


class MlDemandForecast(Base, IDMixin, TimestampMixin):
    __tablename__ = "ml_demand_forecast"

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    month: Mapped[str] = mapped_column(String(16), nullable=False)
    forecast_units: Mapped[float] = mapped_column(Float, nullable=False)
    plan_units: Mapped[float] = mapped_column(Float, nullable=False)
    reliability_grade: Mapped[ReliabilityGrade] = mapped_column(
        SAEnum(ReliabilityGrade, name="reliability_grade"), nullable=False
    )
    grade_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    currency: Mapped[str] = mapped_column(String(12), nullable=False, default="PLN")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="demand_prediction_source"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )

    product: Mapped["Product"] = relationship()


class MlReplenishment(Base, IDMixin, TimestampMixin):
    __tablename__ = "ml_replenishment"

    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    order_up_to: Mapped[float] = mapped_column(Float, nullable=False)
    safety_stock: Mapped[float] = mapped_column(Float, nullable=False)
    recommended_order_qty: Mapped[float] = mapped_column(Float, nullable=False)
    as_of: Mapped[str] = mapped_column(String(32), nullable=False)
    reliability_grade: Mapped[ReliabilityGrade] = mapped_column(
        SAEnum(ReliabilityGrade, name="replenish_reliability_grade"),
        nullable=False,
        default=ReliabilityGrade.A,
    )
    grade_reason: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    currency: Mapped[str] = mapped_column(String(12), nullable=False, default="PLN")
    order_value_pln: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="replenish_prediction_source"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )

    product: Mapped["Product"] = relationship()


class MlPoRisk(Base, IDMixin, TimestampMixin):
    __tablename__ = "ml_po_risk"

    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    expected_lead_days: Mapped[float] = mapped_column(Float, nullable=False)
    p50_lead_days: Mapped[float] = mapped_column(Float, nullable=False)
    p90_lead_days: Mapped[float] = mapped_column(Float, nullable=False)
    p_late: Mapped[float] = mapped_column(Float, nullable=False)
    expected_defect_rate: Mapped[float] = mapped_column(Float, nullable=False)
    expected_defect_units: Mapped[float] = mapped_column(Float, nullable=False)
    p_breach: Mapped[float] = mapped_column(Float, nullable=False)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="po_risk_prediction_source"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )

    po: Mapped["PurchaseOrder"] = relationship()


class MlSupplierRisk(Base, IDMixin, TimestampMixin):
    __tablename__ = "ml_supplier_risk"

    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"), nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    risk_percentile: Mapped[float] = mapped_column(Float, nullable=False)
    band: Mapped[RiskBand] = mapped_column(
        SAEnum(RiskBand, name="supplier_risk_band"), nullable=False
    )
    contributions: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    trend: Mapped[List[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="supplier_risk_prediction_source"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )

    supplier: Mapped["Supplier"] = relationship()


class MlSpendForecast(Base, IDMixin, TimestampMixin):
    __tablename__ = "ml_spend_forecast"

    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    month: Mapped[str] = mapped_column(String(16), nullable=False)
    category: Mapped[str] = mapped_column(String(64), nullable=False, default="ALL")
    forecast_spend: Mapped[float] = mapped_column(Float, nullable=False)
    ci_low: Mapped[float] = mapped_column(Float, nullable=False)
    ci_high: Mapped[float] = mapped_column(Float, nullable=False)
    currency: Mapped[str] = mapped_column(String(12), nullable=False, default="PLN")
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="spend_prediction_source"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )


class MlPriceAnomaly(Base, IDMixin, TimestampMixin):
    __tablename__ = "ml_price_anomalies"

    po_id: Mapped[int] = mapped_column(ForeignKey("purchase_orders.id"), nullable=False, index=True)
    po_item_id: Mapped[Optional[int]] = mapped_column(ForeignKey("purchase_order_items.id"), nullable=True)
    run_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    reason: Mapped[str] = mapped_column(String(120), nullable=False)
    unit_price: Mapped[float] = mapped_column(Float, nullable=False)
    reference_price: Mapped[float] = mapped_column(Float, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    disposition: Mapped[AnomalyDisposition] = mapped_column(
        SAEnum(AnomalyDisposition, name="anomaly_disposition"),
        nullable=False,
        default=AnomalyDisposition.PENDING,
    )
    disposition_note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    disposition_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    disposition_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    disposition_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    is_simulated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    prediction_source: Mapped[PredictionSource] = mapped_column(
        SAEnum(PredictionSource, name="anomaly_prediction_source"),
        nullable=False,
        default=PredictionSource.REPLAY,
    )

    po: Mapped["PurchaseOrder"] = relationship()
    po_item: Mapped[Optional["PurchaseOrderItem"]] = relationship()
