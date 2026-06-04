"""
HeadlessPOS Tenant Model
Core multi-tenancy model — every business that uses the platform is a Tenant.
"""
from __future__ import annotations
import uuid
from enum import Enum
from sqlalchemy import Boolean, Column, DateTime, String, Enum as SQLEnum, Index, ForeignKey, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class TenantPlan(Enum):
    """Subscription plan tiers for tenants"""
    POS_ONLY = "pos_only"
    ECOMMERCE_ONLY = "ecommerce_only"
    FULL_SUITE = "full_suite"


class Tenant(db.Model):
    """
    Core multi-tenancy model.
    Every business (SME) that uses HeadlessPOS is a Tenant.
    All business data (products, orders, staff, customers) is scoped to tenant_id.
    """
    __tablename__ = "tenants"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    # Business identity
    business_name = Column(String(150), nullable=False)
    slug = Column(String(150), unique=True, nullable=False, index=True)  # URL-safe identifier

    # API key for storefront identification (X-API-Key header)
    # Only the hash is stored — plaintext is shown once at provisioning time
    api_key_hash = Column(String(64), unique=True, nullable=True, index=True)  # SHA-256 hex digest
    api_key_prefix = Column(String(20), nullable=True)  # e.g. "hpos_live_abc123" — safe to display

    # Plan / feature gating
    plan = Column(SQLEnum(TenantPlan), nullable=False, default=TenantPlan.POS_ONLY)

    # Status
    is_active = Column(Boolean, nullable=False, default=True)

    # Timestamps
    date_created = Column(DateTime(timezone=True), server_default=func.now())
    date_updated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationships (back-populated from child models)
    staff_users = relationship("StaffUser", back_populates="tenant", lazy="dynamic")
    customers = relationship("Customer", back_populates="tenant", lazy="dynamic")
    deployments = relationship("StorefrontDeployment", back_populates="tenant", lazy="dynamic")

    # Composite index for active tenant lookups
    __table_args__ = (
        Index("ix_tenant_slug_active", "slug", "is_active"),
    )

    def __repr__(self):
        return f"<Tenant {self.business_name}>"

    def to_dict(self, include_api_prefix: bool = True):
        data = {
            "id": str(self.id),
            "business_name": self.business_name,
            "slug": self.slug,
            "plan": self.plan.value,
            "is_active": self.is_active,
            "date_created": self.date_created.isoformat() if self.date_created else None,
        }
        if include_api_prefix:
            data["api_key_prefix"] = self.api_key_prefix
        return data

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


class StorefrontDeployment(db.Model):
    """
    Phase 3: Tracks AI-generated storefront deployments.
    Stores the generated Vercel URL and the AI-generated schema/content.
    """
    __tablename__ = "storefront_deployments"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)

    # Scoped to tenant
    tenant_id = Column(
        UUID(as_uuid=True),
        ForeignKey("tenants.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    vercel_url = Column(String(255), nullable=True)
    template_id = Column(String(100), nullable=True)
    ai_generated_content = Column(JSON, nullable=True)  # Using JSONB for the AI output
    
    deployed_at = Column(DateTime(timezone=True), nullable=True)
    date_created = Column(DateTime(timezone=True), server_default=func.now())

    tenant = relationship("Tenant", back_populates="deployments")

    __table_args__ = (
        Index("ix_deployment_tenant_date", "tenant_id", "date_created"),
    )

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "vercel_url": self.vercel_url,
            "template_id": self.template_id,
            "ai_generated_content": self.ai_generated_content,
            "deployed_at": self.deployed_at.isoformat() if self.deployed_at else None,
            "date_created": self.date_created.isoformat() if self.date_created else None,
        }
