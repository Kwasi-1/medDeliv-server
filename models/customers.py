"""
HeadlessPOS Customer Model
Customers of a specific tenant's online storefront.
Separate from StaffUser — customers shop, staff operate.
"""
from __future__ import annotations
import uuid
from sqlalchemy import Boolean, Column, DateTime, String, ForeignKey, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class Customer(db.Model):
    """
    A customer of a specific tenant's online store.
    Authenticates via Customer JWT (scope='customer').
    Always scoped to a single tenant_id — a customer account on
    Tenant A is entirely separate from any account on Tenant B.
    """
    __tablename__ = "customers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    # Tenant scope — customer belongs to exactly one tenant's storefront
    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # Credentials
    email = Column(String(150), nullable=False, index=True)
    hPassword = Column(String(255), nullable=False)  # bcrypt hash

    # Identity
    first_name = Column(String(80), nullable=False)
    last_name = Column(String(80), nullable=False)

    # Status
    is_active = Column(Boolean, nullable=False, default=True)
    is_email_verified = Column(Boolean, nullable=False, default=False)

    # Auth tracking
    last_login = Column(DateTime(timezone=True), nullable=True)

    # Timestamps
    date_created = Column(DateTime(timezone=True), server_default=func.now())
    date_updated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships
    tenant = relationship("Tenant", back_populates="customers")

    # Composite indexes
    __table_args__ = (
        # email must be unique within a tenant (not globally)
        Index("ix_customer_tenant_email", "tenant_id", "email", unique=True),
        Index("ix_customer_tenant_active", "tenant_id", "is_active"),
    )

    def __repr__(self):
        return f"<Customer {self.email} [tenant:{self.tenant_id}]>"

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "email": self.email,
            "first_name": self.first_name,
            "last_name": self.last_name,
            "is_active": self.is_active,
            "is_email_verified": self.is_email_verified,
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
