"""
HeadlessPOS POS Transaction Model
Records in-store (point-of-sale) sales. Linked to an Order with channel='pos'.
Tracks cashier, payment method, cash tendered, and change given.
"""
from __future__ import annotations
import uuid
from enum import Enum
from sqlalchemy import Column, DateTime, ForeignKey, Numeric, String, Enum as SQLEnum, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class POSPaymentMethod(Enum):
    """
    Payment methods accepted at the POS terminal.
    - CASH: physical cash; change_given is calculated by the backend
    - MOBILE_MONEY: MTN MoMo / AirtelTigo via Paystack
    - CARD: card payment via Paystack
    """
    CASH = "cash"
    MOBILE_MONEY = "mobile_money"
    CARD = "card"

class ShiftStatus(Enum):
    OPEN = "open"
    CLOSED = "closed"

class Shift(db.Model):
    """
    POS shift or cash drawer session for a cashier.
    """
    __tablename__ = "pos_shifts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    cashier_id = Column(UUID(as_uuid=True), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True, index=True)
    
    status = Column(SQLEnum(ShiftStatus), nullable=False, default=ShiftStatus.OPEN)
    
    opening_float = Column(Numeric(12, 2), nullable=False, default=0.00)
    closing_count = Column(Numeric(12, 2), nullable=True)
    expected_cash = Column(Numeric(12, 2), nullable=True)
    variance = Column(Numeric(12, 2), nullable=True)
    
    opened_at = Column(DateTime(timezone=True), server_default=func.now())
    closed_at = Column(DateTime(timezone=True), nullable=True)

    cashier = relationship("StaffUser")
    transactions = relationship("POSTransaction", back_populates="shift", lazy="dynamic")

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "cashier_id": str(self.cashier_id) if self.cashier_id else None,
            "status": self.status.value,
            "opening_float": float(self.opening_float),
            "closing_count": float(self.closing_count) if self.closing_count is not None else None,
            "expected_cash": float(self.expected_cash) if self.expected_cash is not None else None,
            "variance": float(self.variance) if self.variance is not None else None,
            "opened_at": self.opened_at.isoformat() if self.opened_at else None,
            "closed_at": self.closed_at.isoformat() if self.closed_at else None
        }


class POSTransaction(db.Model):
    """
    POS-specific record for in-store sales.
    Created when a cashier processes a sale through the POS terminal.
    Always paired with an Order (channel='pos').
    """
    __tablename__ = "pos_transactions"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    # Tenant scope
    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # Linked Order (must have channel='pos')
    order_id = Column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,  # one POSTransaction per Order
        index=True
    )

    # Cashier who processed the sale
    cashier_id = Column(
        UUID(as_uuid=True),
        ForeignKey("staff_users.id", ondelete="SET NULL"),
        nullable=True,  # nullable in case staff is deleted; history is preserved
        index=True
    )

    # Linked Shift
    shift_id = Column(
        UUID(as_uuid=True),
        ForeignKey("pos_shifts.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    # Payment details
    payment_method = Column(SQLEnum(POSPaymentMethod), nullable=False)
    amount_tendered = Column(Numeric(12, 2), nullable=False)   # amount the customer gave/paid
    change_given = Column(Numeric(12, 2), nullable=False, default=0)  # only relevant for CASH

    # Paystack reference (populated for MOBILE_MONEY and CARD payments)
    paystack_reference = Column(String(100), nullable=True, index=True)

    # Timestamps
    date_created = Column(DateTime(timezone=True), server_default=func.now())

    # Relationships
    cashier = relationship("StaffUser", back_populates="pos_transactions")
    shift = relationship("Shift", back_populates="transactions")

    # Composite indexes for cashier history and tenant-level reporting
    __table_args__ = (
        Index("ix_pos_tenant_created", "tenant_id", "date_created"),
        Index("ix_pos_cashier_created", "cashier_id", "date_created"),
    )

    def __repr__(self):
        return f"<POSTransaction {self.id} [{self.payment_method.value}]>"

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "order_id": str(self.order_id),
            "cashier_id": str(self.cashier_id) if self.cashier_id else None,
            "shift_id": str(self.shift_id) if self.shift_id else None,
            "payment_method": self.payment_method.value,
            "amount_tendered": float(str(self.amount_tendered)),
            "change_given": float(str(self.change_given)),
            "paystack_reference": self.paystack_reference,
            "date_created": self.date_created.isoformat() if self.date_created else None,
        }
