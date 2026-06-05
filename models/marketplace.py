"""
MedDeliv Marketplace Models
Platform-wide models that are NOT tenant-scoped.

MarketplaceCustomer — a consumer who can browse and order from ANY pharmacy
    on the MedDeliv marketplace. Unlike Customer (models/customers.py) which is
    always scoped to a single tenant, a MarketplaceCustomer has no tenant_id.
    Auth scope: 'marketplace_customer'
"""
from __future__ import annotations
import uuid
from sqlalchemy import Boolean, Column, DateTime, String, Index
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func

from helpers.extensions.database import db


class MarketplaceCustomer(db.Model):
    """
    Platform-wide consumer account for the MedDeliv storefront marketplace.

    Key differences from models/customers.py (Customer):
        - NO tenant_id — one account works across all partner pharmacies
        - Auth scope = 'marketplace_customer' (not 'customer')
        - JWT has no tenant_id embedded; tenant context comes from X-API-Key
          on pharmacy-specific requests (checkout, addresses, etc.)
    """
    __tablename__ = "marketplace_customers"

    id            = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    # Credentials
    email         = Column(String(150), unique=True, nullable=False, index=True)
    phone         = Column(String(20), nullable=True)
    hPassword     = Column(String(255), nullable=False)  # bcrypt / pbkdf2 hash

    # Identity
    first_name    = Column(String(80), nullable=False)
    last_name     = Column(String(80), nullable=False)
    profile_image = Column(String(255), nullable=True)   # Cloudinary URL

    # Status
    is_active     = Column(Boolean, nullable=False, default=True)
    is_verified   = Column(Boolean, nullable=False, default=False)

    # Auth tracking
    last_login    = Column(DateTime(timezone=True), nullable=True)

    # Timestamps
    date_created  = Column(DateTime(timezone=True), server_default=func.now())
    date_updated  = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Extra index on email (already unique but adding explicit for filtering)
    __table_args__ = (
        Index("ix_marketplace_customer_email", "email"),
    )

    def __repr__(self):
        return f"<MarketplaceCustomer {self.email}>"

    def to_dict(self) -> dict:
        return {
            "id":            str(self.id),
            "email":         self.email,
            "phone":         self.phone,
            "first_name":    self.first_name,
            "last_name":     self.last_name,
            "full_name":     f"{self.first_name} {self.last_name}",
            "profile_image": self.profile_image,
            "is_active":     self.is_active,
            "is_verified":   self.is_verified,
            "last_login":    self.last_login.isoformat() if self.last_login else None,
            "date_created":  self.date_created.isoformat() if self.date_created else None,
            "date_updated":  self.date_updated.isoformat() if self.date_updated else None,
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
