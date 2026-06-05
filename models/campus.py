"""
MedDeliv Campus Delivery and Rates Models
"""
from __future__ import annotations
import uuid
from typing import Any
from sqlalchemy import Boolean, Column, DateTime, String, ForeignKey, Index, Numeric, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class University(db.Model):
    """
    University campus model.
    """
    __tablename__ = "universities"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    name = Column(String(150), nullable=False)
    city = Column(String(100), nullable=False, default="Accra")
    slug = Column(String(100), unique=True, nullable=False, index=True)
    is_active = Column(Boolean, nullable=False, default=True)
    date_created = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    halls = relationship("Hall", back_populates="university", lazy="dynamic", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_university_slug_active", "slug", "is_active"),
    )

    def __repr__(self):
        return f"<University {self.name}>"

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "name": self.name,
            "city": self.city,
            "slug": self.slug,
            "is_active": self.is_active,
            "date_created": self.date_created.isoformat() if self.date_created else None
        }


class Hall(db.Model):
    """
    Residence Hall/Dormitory scoped to a University.
    """
    __tablename__ = "halls"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    university_id = Column(UUID(as_uuid=True), ForeignKey("universities.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(150), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    date_created = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    university = relationship("University", back_populates="halls")

    def __repr__(self):
        return f"<Hall {self.name}>"

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "university_id": str(self.university_id),
            "name": self.name,
            "is_active": self.is_active,
            "date_created": self.date_created.isoformat() if self.date_created else None
        }


class DeliveryAddress(db.Model):
    """
    Customer delivery address (either on-campus or off-campus).
    """
    __tablename__ = "delivery_addresses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    customer_id = Column(UUID(as_uuid=True), ForeignKey("marketplace_customers.id", ondelete="CASCADE"), nullable=False, index=True)
    label = Column(String(100), nullable=False, default="Home")
    university_id = Column(UUID(as_uuid=True), ForeignKey("universities.id", ondelete="SET NULL"), nullable=True)
    hall_id = Column(UUID(as_uuid=True), ForeignKey("halls.id", ondelete="SET NULL"), nullable=True)
    room_number = Column(String(30), nullable=True)
    street_address = Column(String(255), nullable=True)  # For off-campus addresses
    is_default = Column(Boolean, nullable=False, default=False)
    date_created = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    # Relationships
    customer = relationship("MarketplaceCustomer", lazy="select")
    university = relationship("University", lazy="select")
    hall = relationship("Hall", lazy="select")

    def __repr__(self):
        return f"<DeliveryAddress {self.label} for Customer {self.customer_id}>"

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "customer_id": str(self.customer_id),
            "label": self.label,
            "university_id": str(self.university_id) if self.university_id else None,
            "hall_id": str(self.hall_id) if self.hall_id else None,
            "room_number": self.room_number,
            "street_address": self.street_address,
            "is_default": self.is_default,
            "date_created": self.date_created.isoformat() if self.date_created else None,
            # Convenient helper fields for UI/frontend representation
            "university_name": self.university.name if self.university else None,
            "hall_name": self.hall.name if self.hall else None,
        }


class DeliveryRate(db.Model):
    """
    Delivery rate configuration (scoped to a university, or NULL for off-campus default).
    """
    __tablename__ = "delivery_rates"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    university_id = Column(UUID(as_uuid=True), ForeignKey("universities.id", ondelete="CASCADE"), nullable=True, unique=True, index=True)
    label = Column(String(100), nullable=False)
    fee = Column(Numeric(10, 2), nullable=False)
    is_active = Column(Boolean, nullable=False, default=True)
    date_created = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    date_updated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    # Relationships
    university = relationship("University", lazy="select")

    def __repr__(self):
        return f"<DeliveryRate {self.label}: GHS {self.fee}>"

    def to_dict(self) -> dict:
        return {
            "id": str(self.id),
            "university_id": str(self.university_id) if self.university_id else None,
            "label": self.label,
            "fee": float(str(self.fee)) if self.fee is not None else 0.0,
            "is_active": self.is_active,
            "date_created": self.date_created.isoformat() if self.date_created else None,
            "date_updated": self.date_updated.isoformat() if self.date_updated else None,
            "university_name": self.university.name if self.university else None
        }
