"""
models/inventory.py
Inventory management models for HeadlessPOS. Includes Suppliers, Purchase Orders, 
Stock Movements, and Expenses.
"""
from __future__ import annotations
import uuid
from enum import Enum
from sqlalchemy import Column, String, Float, Integer, Boolean, DateTime, ForeignKey, Enum as SQLEnum, Text, Numeric
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db

# ─────────────────────────────────────────────────────────────────────────────
# Enums
# ─────────────────────────────────────────────────────────────────────────────

class PurchaseOrderStatus(Enum):
    DRAFT = "draft"
    ORDERED = "ordered"
    RECEIVED = "received"
    CANCELLED = "cancelled"


class StockMovementType(Enum):
    PURCHASE_ORDER = "purchase_order"
    POS_SALE = "pos_sale"
    ECOMMERCE_SALE = "ecommerce_sale"
    MANUAL_ADJUSTMENT = "manual_adjustment"
    RETURN = "return"


class ExpenseCategory(Enum):
    RENT = "rent"
    UTILITIES = "utilities"
    SALARIES = "salaries"
    MARKETING = "marketing"
    MAINTENANCE = "maintenance"
    SUPPLIES = "supplies"
    SOFTWARE = "software"
    TAXES = "taxes"
    OTHER = "other"

# ─────────────────────────────────────────────────────────────────────────────
# Supplier
# ─────────────────────────────────────────────────────────────────────────────

class Supplier(db.Model):
    """
    Suppliers of inventory for the tenant.
    """
    __tablename__ = "suppliers"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False, index=True)
    
    name = Column(String(150), nullable=False)
    contact_person = Column(String(100), nullable=True)
    email = Column(String(150), nullable=True)
    phone = Column(String(50), nullable=True)
    address = Column(Text, nullable=True)
    tax_id = Column(String(100), nullable=True)
    
    is_active = Column(Boolean, nullable=False, default=True)
    date_created = Column(DateTime(timezone=True), server_default=func.now())
    date_updated = Column(DateTime(timezone=True), onupdate=func.now())

    tenant = relationship("Tenant", backref="suppliers")
    purchase_orders = relationship("PurchaseOrder", back_populates="supplier", lazy="dynamic")

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "name": self.name,
            "contact_person": self.contact_person,
            "email": self.email,
            "phone": self.phone,
            "address": self.address,
            "tax_id": self.tax_id,
            "isActive": self.is_active,
            "dateCreated": self.date_created.isoformat() if self.date_created else None
        }

# ─────────────────────────────────────────────────────────────────────────────
# Purchase Order
# ─────────────────────────────────────────────────────────────────────────────

class PurchaseOrder(db.Model):
    """
    Purchase Order for restocking inventory from a Supplier.
    """
    __tablename__ = "purchase_orders"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False, index=True)
    supplier_id = Column(UUID(as_uuid=True), ForeignKey('suppliers.id', ondelete='CASCADE'), nullable=False)
    
    reference_number = Column(String(50), nullable=False, index=True)
    status = Column(SQLEnum(PurchaseOrderStatus), nullable=False, default=PurchaseOrderStatus.DRAFT)
    
    order_date = Column(DateTime(timezone=True), nullable=True)
    expected_delivery_date = Column(DateTime(timezone=True), nullable=True)
    actual_delivery_date = Column(DateTime(timezone=True), nullable=True)
    
    notes = Column(Text, nullable=True)
    total_amount = Column(Numeric(12, 2), nullable=False, default=0.00)
    
    date_created = Column(DateTime(timezone=True), server_default=func.now())
    date_updated = Column(DateTime(timezone=True), onupdate=func.now())

    tenant = relationship("Tenant", backref="purchase_orders")
    supplier = relationship("Supplier", back_populates="purchase_orders")
    items = relationship("PurchaseOrderItem", back_populates="purchase_order", cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "supplier_id": str(self.supplier_id),
            "supplierName": self.supplier.name if self.supplier else None,
            "referenceNumber": self.reference_number,
            "status": self.status.value,
            "orderDate": self.order_date.isoformat() if self.order_date else None,
            "expectedDeliveryDate": self.expected_delivery_date.isoformat() if self.expected_delivery_date else None,
            "actualDeliveryDate": self.actual_delivery_date.isoformat() if self.actual_delivery_date else None,
            "notes": self.notes,
            "totalAmount": float(self.total_amount),
            "dateCreated": self.date_created.isoformat() if self.date_created else None,
            "items": [item.to_dict() for item in self.items]
        }

class PurchaseOrderItem(db.Model):
    """
    Line items within a Purchase Order.
    """
    __tablename__ = "purchase_order_items"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False)
    purchase_order_id = Column(UUID(as_uuid=True), ForeignKey('purchase_orders.id', ondelete='CASCADE'), nullable=False)
    product_id = Column(UUID(as_uuid=True), ForeignKey('products.id', ondelete='CASCADE'), nullable=False)
    
    quantity_ordered = Column(Integer, nullable=False)
    quantity_received = Column(Integer, nullable=False, default=0)
    cost_price = Column(Numeric(12, 2), nullable=False)
    subtotal = Column(Numeric(12, 2), nullable=False)

    purchase_order = relationship("PurchaseOrder", back_populates="items")
    product = relationship("Product")

    def to_dict(self):
        return {
            "id": str(self.id),
            "productId": str(self.product_id),
            "productName": self.product.name if self.product else None,
            "productSku": self.product.sku if self.product else None,
            "quantityOrdered": self.quantity_ordered,
            "quantityReceived": self.quantity_received,
            "costPrice": float(self.cost_price),
            "subtotal": float(self.subtotal)
        }

# ─────────────────────────────────────────────────────────────────────────────
# Stock Movement (Audit Trail)
# ─────────────────────────────────────────────────────────────────────────────

class StockMovement(db.Model):
    """
    Audit trail for changes to product inventory levels.
    """
    __tablename__ = "stock_movements"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False, index=True)
    product_id = Column(UUID(as_uuid=True), ForeignKey('products.id', ondelete='CASCADE'), nullable=False, index=True)
    
    reference_type = Column(SQLEnum(StockMovementType), nullable=False)
    reference_id = Column(String(100), nullable=True)  # ID of Order, POSTransaction, PurchaseOrder, etc.
    
    quantity_change = Column(Integer, nullable=False)
    previous_quantity = Column(Integer, nullable=False)
    new_quantity = Column(Integer, nullable=False)
    
    date_created = Column(DateTime(timezone=True), server_default=func.now(), index=True)

    product = relationship("Product")

    def to_dict(self):
        return {
            "id": str(self.id),
            "productId": str(self.product_id),
            "productName": self.product.name if self.product else None,
            "referenceType": self.reference_type.value,
            "referenceId": self.reference_id,
            "quantityChange": self.quantity_change,
            "previousQuantity": self.previous_quantity,
            "newQuantity": self.new_quantity,
            "dateCreated": self.date_created.isoformat() if self.date_created else None
        }

# ─────────────────────────────────────────────────────────────────────────────
# Expense
# ─────────────────────────────────────────────────────────────────────────────

class Expense(db.Model):
    """
    Expenses logged by the tenant (petty cash, rent, salaries, etc.).
    """
    __tablename__ = "expenses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey('tenants.id', ondelete='CASCADE'), nullable=False, index=True)
    
    category = Column(SQLEnum(ExpenseCategory), nullable=False)
    description = Column(Text, nullable=False)
    amount = Column(Numeric(12, 2), nullable=False)
    date_incurred = Column(DateTime(timezone=True), nullable=False)
    
    receipt_url = Column(String(500), nullable=True)
    
    recorded_by = Column(UUID(as_uuid=True), ForeignKey('staff_users.id', ondelete='SET NULL'), nullable=True)
    is_voided = Column(Boolean, nullable=False, default=False)
    
    date_created = Column(DateTime(timezone=True), server_default=func.now())
    date_updated = Column(DateTime(timezone=True), onupdate=func.now())

    staff = relationship("StaffUser")

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id),
            "category": self.category.value,
            "description": self.description,
            "amount": float(self.amount),
            "dateIncurred": self.date_incurred.isoformat() if self.date_incurred else None,
            "receiptUrl": self.receipt_url,
            "recordedBy": str(self.recorded_by) if self.recorded_by else None,
            "recordedByName": f"{self.staff.first_name} {self.staff.last_name}" if self.staff else None,
            "isVoided": self.is_voided,
            "dateCreated": self.date_created.isoformat() if self.date_created else None
        }
