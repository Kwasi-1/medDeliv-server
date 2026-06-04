"""
HeadlessPOS Staff User Model
Tenant-scoped staff members (owner, manager, cashier) who operate the POS and admin portal.
"""
from __future__ import annotations
import uuid
from enum import Enum
from sqlalchemy import Boolean, Column, DateTime, String, Enum as SQLEnum, ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class StaffRole(Enum):
    """
    Staff roles within a tenant.
    - OWNER: full access — settings, staff management, payouts, all reports
    - MANAGER: product/order/inventory management, can view analytics
    - CASHIER: POS terminal only — process sales, view own transactions
    """
    OWNER = "owner"
    MANAGER = "manager"
    CASHIER = "cashier"


class StaffUser(db.Model):
    """
    Tenant staff member.
    Authenticates via Staff JWT (scope='staff').
    Always scoped to a single tenant_id.
    """
    __tablename__ = "staff_users"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    # Tenant scope — every staff member belongs to exactly one tenant
    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # Credentials
    email = Column(String(150), nullable=False, index=True)
    hPassword = Column(String(255), nullable=False)  # bcrypt hash
    
    # 4-digit PIN for quick POS access
    pos_pin_hash = Column(String(255), nullable=True)
    last_pin_change = Column(DateTime(timezone=True), nullable=True)

    # Identity
    first_name = Column(String(80), nullable=False)
    last_name = Column(String(80), nullable=False)

    # Role determines which endpoints this staff member can access
    role = Column(SQLEnum(StaffRole), nullable=False, default=StaffRole.CASHIER)

    # Status
    is_active = Column(Boolean, nullable=False, default=True)

    # Auth tracking
    last_login = Column(DateTime(timezone=True), nullable=True)

    # Timestamps
    date_created = Column(DateTime(timezone=True), server_default=func.now())
    date_updated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="staff_users")
    pos_transactions = relationship("POSTransaction", back_populates="cashier", lazy="dynamic")

    # Composite indexes
    __table_args__ = (
        # email must be unique within a tenant (not globally)
        Index("ix_staff_tenant_email", "tenant_id", "email", unique=True),
        Index("ix_staff_tenant_role", "tenant_id", "role"),
    )

    def __repr__(self):
        return f"<StaffUser {self.email} [{self.role.value}]>"

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "email": self.email,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "role": self.role.value,
            "is_active": self.is_active,
            "last_login": self.last_login.isoformat() if self.last_login else None,
            "date_created": self.date_created.isoformat() if self.date_created else None,
        }

    def save(self):
        db.session.add(self)
        db.session.commit()
        return self

    def delete(self):
        db.session.delete(self)
        db.session.commit()

    def update(self, **kwargs):
        for key, value in kwargs.items():
            if hasattr(self, key):
                setattr(self, key, value)
        db.session.commit()
        return self
