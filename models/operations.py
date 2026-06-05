"""
Campuzon Operations Models
Products, Orders, Transactions, Escrow, and Buyer Protection
"""
from __future__ import annotations
import uuid
from enum import Enum
from typing import Any
from sqlalchemy import Boolean, Column, DateTime, Enum as SQLEnum, ForeignKey, func, Integer, Numeric, String, TEXT, Index, CheckConstraint, JSON
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class Category(Enum):
    """Product categories"""
    BEAUTY = "beauty"
    ELECTRONICS = "electronics"
    FASHION = "fashion"
    GROCERIES = "groceries"
    BOOKS = "books"
    STATIONERY = "stationery"
    SERVICES = "services"
    FOOD = "food"
    OTHER = "other"


class ProductStatus(Enum):
    """Product listing status"""
    DRAFT = "draft"
    ACTIVE = "active"
    SOLD_OUT = "sold_out"
    PAUSED = "paused"
    DELETED = "deleted"


# ── MedDeliv: Pharmacy-specific enums ────────────────────────────────────────────

class DosageForm(Enum):
    """Physical form the medication is dispensed in."""
    TABLET      = "tablet"
    CAPSULE     = "capsule"
    SYRUP       = "syrup"
    INJECTION   = "injection"
    CREAM       = "cream"
    DROPS       = "drops"
    INHALER     = "inhaler"
    SUPPOSITORY = "suppository"
    PATCH       = "patch"
    OTHER       = "other"


class DrugCategory(Enum):
    """
    Structured drug category for marketplace filtering.
    Replaces the legacy free-text Category enum for pharmacy products;
    the original Category field is kept for backwards compatibility.
    """
    ANALGESICS        = "analgesics"
    ANTIBIOTICS       = "antibiotics"
    ANTIMALARIALS     = "antimalarials"
    ANTIFUNGALS       = "antifungals"
    VITAMINS          = "vitamins"
    ANTIHYPERTENSIVES = "antihypertensives"
    ANTIDIABETICS     = "antidiabetics"
    ANTIHISTAMINES    = "antihistamines"
    SKINCARE          = "skincare"
    FAMILY_PLANNING   = "family_planning"
    GENERAL_OTC       = "general_otc"
    OTHER             = "other"

# ──────────────────────────────────────────────────────────────────────────────


class Product(db.Model):
    """Product model with full features"""
    __tablename__ = "products"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=True, index=True)

    # ── HeadlessPOS: tenant scope ────────────────────────────────────────────
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    # ────────────────────────────────────────────────────────────────────────

    # Product details
    name = Column(String(100), nullable=False, index=True)
    slug = Column(String(120), nullable=False, index=True)
    description = Column(TEXT, nullable=False)
    price = Column(Numeric(10, 2), nullable=False)
    comparePrice = Column(Numeric(10, 2), nullable=True)  # Original price for discounts
    quantity = Column(Integer, nullable=False, default=0)
    minOrderQuantity = Column(Integer, nullable=False, default=1)
    maxOrderQuantity = Column(Integer, nullable=True)

    # ── HeadlessPOS: POS barcode / SKU lookup ────────────────────────────────
    sku = Column(String(100), nullable=True, index=True)  # Critical for POS barcode scanning
    # ────────────────────────────────────────────────────────────────────────

    # ── MedDeliv: Pharmacy product fields ──────────────────────────────────────
    # Structured drug metadata. All nullable so existing non-pharmacy
    # tenants are unaffected.
    generic_name   = Column(String(200), nullable=True)   # INN / active ingredient name
    brand_name     = Column(String(200), nullable=True)   # Trade / brand name (may differ from name)
    dosage_form    = Column(SQLEnum(DosageForm), nullable=True)   # tablet, syrup, etc.
    strength       = Column(String(50), nullable=True)    # e.g. "500mg", "250mg/5ml"
    drug_category  = Column(SQLEnum(DrugCategory), nullable=True) # structured category for filtering
    requires_rx    = Column(Boolean, nullable=False, default=False)  # Prescription-only flag
    manufacturer   = Column(String(150), nullable=True)   # Manufacturer / distributor
    nafdac_number  = Column(String(50), nullable=True)    # Ghana FDA / NAFDAC reg. number
    # ────────────────────────────────────────────────────────────────────────

    # Media
    images = Column(JSON, nullable=False, default=[])
    thumbnail = Column(String(255), nullable=True)
    
    # Categorization
    category = Column(SQLEnum(Category), nullable=False, index=True)
    tags = Column(JSON, nullable=True, default=[])
    
    # Status
    status = Column(SQLEnum(ProductStatus), nullable=False, default=ProductStatus.DRAFT)
    isActive = Column(Boolean, nullable=False, default=True)
    isFeatured = Column(Boolean, nullable=False, default=False)
    featuredAt = Column(DateTime(timezone=True), nullable=True)  # When product was featured
    featuredExpiresAt = Column(DateTime(timezone=True), nullable=True)  # When featured status expires
    
    # Analytics
    viewCount = Column(Integer, nullable=False, default=0)
    soldCount = Column(Integer, nullable=False, default=0)
    rating = Column(Numeric(2, 1), nullable=True)
    reviewCount = Column(Integer, nullable=False, default=0)
    
    # Timestamps
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    store = relationship("Store", back_populates="products")
    tenant = relationship("Tenant", foreign_keys=[tenant_id], lazy="select")
    order_items = relationship("OrderItem", back_populates="product", lazy="dynamic")
    wishlist_items = relationship("Wishlist", back_populates="product", lazy="dynamic")
    reviews = relationship("Review", back_populates="product", lazy="dynamic")
    
    # Indexes and constraints
    __table_args__ = (
        Index('ix_product_store_status', 'storeID', 'status'),
        Index('ix_product_category_active', 'category', 'isActive'),
        Index('ix_product_featured', 'isFeatured', 'isActive'),
        # ── HeadlessPOS composite indexes (Section 11) ───────────────────────
        Index('ix_product_tenant_status', 'tenant_id', 'status'),
        Index('ix_product_tenant_sku', 'tenant_id', 'sku'),
        # ── MedDeliv: pharmacy filtering indexes ────────────────────────────
        Index('ix_product_tenant_drug_category', 'tenant_id', 'drug_category'),
        Index('ix_product_tenant_requires_rx', 'tenant_id', 'requires_rx'),
        # ─────────────────────────────────────────────────────────────────────
        CheckConstraint('price >= 0', name='positive_price'),
        CheckConstraint('quantity >= 0', name='non_negative_quantity'),
    )
    
    def __repr__(self):
        return f'<Product {self.name}>'
    
    def to_dict(self, include_store: bool = False):
        data = {
            "id": str(self.id),
            "storeId": str(self.storeID) if self.storeID else None,
            "tenantId": str(self.tenant_id) if self.tenant_id else None,
            "name": self.name,
            "slug": self.slug,
            "description": self.description,
            "price": float(str(self.price)) if self.price is not None else 0.0,
            "comparePrice": float(str(self.comparePrice)) if self.comparePrice is not None else None,
            "quantity": self.quantity,
            "sku": self.sku,
            "images": self.images,
            "thumbnail": self.thumbnail,
            # Legacy free-text category (kept for backwards compatibility)
            "category": self.category.value if self.category is not None else None,
            "tags": self.tags,
            "status": self.status.value if self.status is not None else None,
            "isActive": self.isActive,
            "isFeatured": self.isFeatured,
            "featuredAt": self.featuredAt.isoformat() if self.featuredAt is not None else None,
            "featuredExpiresAt": self.featuredExpiresAt.isoformat() if self.featuredExpiresAt is not None else None,
            "rating": float(str(self.rating)) if self.rating is not None else None,
            "reviewCount": self.reviewCount,
            "viewCount": self.viewCount,
            "soldCount": self.soldCount,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None,
            # ── MedDeliv: pharmacy fields ────────────────────────────────────────────
            "generic_name":  self.generic_name,
            "brand_name":    self.brand_name,
            "dosage_form":   self.dosage_form.value if self.dosage_form is not None else None,
            "strength":      self.strength,
            "drug_category": self.drug_category.value if self.drug_category is not None else None,
            "requires_rx":   self.requires_rx,
            "manufacturer":  self.manufacturer,
            "nafdac_number": self.nafdac_number,
            # ───────────────────────────────────────────────────────────────────────
        }
        if include_store and self.store:
            data["store"] = {
                "id": str(self.store.id),
                "name": self.store.storeName,
                "slug": self.store.storeSlug
            }
        return data
    
    def check_featured_expiry(self):
        """Check and handle featured expiry. Returns True if was expired and updated."""
        from datetime import datetime
        if bool(self.isFeatured) and self.featuredExpiresAt is not None and bool(self.featuredExpiresAt <= datetime.utcnow()):
            self.isFeatured = False
            self.dateUpdated = datetime.utcnow()
            return True
        return False
    
    @classmethod
    def expire_featured_products(cls, store_id=None):
        """
        Expire all featured products past their expiry date.
        Optionally filter by store_id.
        Returns list of expired product IDs.
        """
        from datetime import datetime
        from helpers.extensions.database import db
        
        now = datetime.utcnow()
        query = cls.query.filter(
            cls.isFeatured == True,  # noqa: E712  # type: ignore[arg-type]
            cls.featuredExpiresAt.isnot(None),
            cls.featuredExpiresAt <= now
        )
        
        if store_id:
            query = query.filter(cls.storeID == store_id)
        
        expired_products = query.all()
        expired_ids = []
        
        for product in expired_products:
            product.isFeatured = False
            product.dateUpdated = now
            expired_ids.append(str(product.id))
        
        if expired_ids:
            db.session.commit()
        
        return expired_ids


class OrderStatus(Enum):
    """Order status tracking"""
    OFFERED = "offered" # first state of the order, awaiting acceptance
    REJECTED = "rejected" # rejected by the store
    PENDING = "pending"  # Order accepted, awaiting payment
    PENDING_RX = "pending_rx"  # Awaiting prescription approval
    CONFIRMED = "confirmed"  # Prescription approved, order confirmed
    PAID = "paid"  # Payment received, in escrow
    PROCESSING = "processing"  # Seller preparing order
    SHIPPED = "shipped"  # Order shipped/ready for pickup
    DELIVERED = "delivered"  # Buyer confirmed delivery
    COMPLETED = "completed"  # Escrow released to seller
    CANCELLED = "cancelled"  # Order cancelled
    REFUNDED = "refunded"  # Order refunded
    DISPUTED = "disputed"  # Buyer raised dispute


class DeliveryMethod(Enum):
    """Order delivery methods"""
    PICKUP = "pickup"
    DELIVERY = "delivery"
    DIGITAL = "digital"


class OrderItem(db.Model):
    """Individual items in an order"""
    __tablename__ = "order_items"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    orderID = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    productID = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True)

    # ── HeadlessPOS: tenant scope ────────────────────────────────────────────
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    # ────────────────────────────────────────────────────────────────────────

    # Snapshot of product at time of order
    productName = Column(String(100), nullable=False)
    productImage = Column(String(255), nullable=True)
    unitPrice = Column(Numeric(10, 2), nullable=False)
    quantity = Column(Integer, nullable=False, default=1)
    subtotal = Column(Numeric(12, 2), nullable=False)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    order = relationship("Order", back_populates="items")
    product = relationship("Product", back_populates="order_items")
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "productId": str(self.productID) if self.productID is not None else None,
            "productID": str(self.productID) if self.productID is not None else None,
            "productName": self.productName,
            "productImage": self.productImage,
            "unitPrice": float(str(self.unitPrice)) if self.unitPrice is not None else 0.0,
            "quantity": self.quantity,
            "subtotal": float(str(self.subtotal)) if self.subtotal is not None else 0.0
        }


class OrderChannel(Enum):
    """Whether order came from online storefront or physical POS terminal"""
    ONLINE = "online"
    POS = "pos"


class Order(db.Model):
    """Order model with buyer protection"""
    __tablename__ = "orders"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    orderNumber = Column(String(25), unique=True, nullable=False, index=True)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="SET NULL"), nullable=True, index=True)

    # ── HeadlessPOS: tenant scope ────────────────────────────────────────────
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    # Online orders link to a Customer; POS orders may be anonymous (walk-in)
    customer_id = Column(UUID(as_uuid=True), ForeignKey("customers.id", ondelete="SET NULL"), nullable=True, index=True)
    # Channel determines whether POS or online storefront placed the order
    channel = Column(SQLEnum(OrderChannel), nullable=True, default=OrderChannel.ONLINE)

    # ── MedDeliv Extensions ──────────────────────────────────────────────────
    marketplace_customer_id = Column(UUID(as_uuid=True), ForeignKey("marketplace_customers.id", ondelete="SET NULL"), nullable=True, index=True)
    delivery_address_id = Column(UUID(as_uuid=True), ForeignKey("delivery_addresses.id", ondelete="SET NULL"), nullable=True, index=True)
    # ────────────────────────────────────────────────────────────────────────
    # ────────────────────────────────────────────────────────────────────────

    # Order details
    status = Column(SQLEnum(OrderStatus), nullable=False, default=OrderStatus.OFFERED, index=True)
    deliveryMethod = Column(SQLEnum(DeliveryMethod), nullable=False, default=DeliveryMethod.PICKUP)
    dateAccepted = Column(DateTime(timezone=True), nullable=True)
    
    # Amounts
    subtotal = Column(Numeric(12, 2), nullable=False)
    deliveryFee = Column(Numeric(10, 2), nullable=False, default=0)
    serviceFee = Column(Numeric(10, 2), nullable=False, default=0)
    discount = Column(Numeric(10, 2), nullable=False, default=0)
    totalAmount = Column(Numeric(12, 2), nullable=False)
    
    # Delivery info
    deliveryAddress = Column(TEXT, nullable=True)
    deliveryNotes = Column(TEXT, nullable=True)
    # Campus delivery fields removed (HeadlessPOS Step 4): institutionID, hallID, addressID
    
    # Buyer protection timestamps
    paidAt = Column(DateTime(timezone=True), nullable=True)
    shippedAt = Column(DateTime(timezone=True), nullable=True)
    deliveredAt = Column(DateTime(timezone=True), nullable=True)
    completedAt = Column(DateTime(timezone=True), nullable=True)
    autoConfirmAt = Column(DateTime(timezone=True), nullable=True)  # Auto-confirm if buyer doesn't respond
    
    # Communication
    buyerNote = Column(TEXT, nullable=True)
    sellerNote = Column(TEXT, nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="orders")
    store = relationship("Store", back_populates="orders")
    tenant = relationship("Tenant", foreign_keys=[tenant_id], lazy="select")  # HeadlessPOS
    items = relationship("OrderItem", back_populates="order", lazy="selectin")
    transactions = relationship("Transaction", back_populates="order", lazy="dynamic")
    escrow = relationship("Escrow", back_populates="order", uselist=False)
    dispute = relationship("Dispute", back_populates="order", uselist=False)

    # ── MedDeliv Relationships ────────────────────────────────────────────────
    marketplace_customer = relationship("MarketplaceCustomer", foreign_keys=[marketplace_customer_id], lazy="select")
    delivery_address = relationship("DeliveryAddress", foreign_keys=[delivery_address_id], lazy="select")
    # ────────────────────────────────────────────────────────────────────────
    
    # Indexes
    __table_args__ = (
        Index('ix_order_user_status', 'userID', 'status'),
        Index('ix_order_store_status', 'storeID', 'status'),
        Index('ix_order_date', 'dateCreated'),
        # ── HeadlessPOS composite indexes (Section 11) ───────────────────────
        Index('ix_order_tenant_created', 'tenant_id', 'dateCreated'),
        Index('ix_order_tenant_status', 'tenant_id', 'status'),
        Index('ix_order_tenant_channel', 'tenant_id', 'channel'),
        # ────────────────────────────────────────────────────────────────────
    )
    
    def __repr__(self):
        return f'<Order {self.orderNumber}>'
    
    def to_dict(self, include_items: bool = True):
        data = {
            "id": str(self.id),
            "userId": str(self.userID),
            "storeId": str(self.storeID),
            "orderNumber": self.orderNumber,
            "status": self.status.value if self.status is not None else None,
            "deliveryMethod": self.deliveryMethod.value if self.deliveryMethod is not None else None,
            "subtotal": float(str(self.subtotal)) if self.subtotal is not None else 0.0,
            "deliveryFee": float(str(self.deliveryFee)) if self.deliveryFee is not None else 0.0,
            "serviceFee": float(str(self.serviceFee)) if self.serviceFee is not None else 0.0,
            "discount": float(str(self.discount)) if self.discount is not None else 0.0,
            "totalAmount": float(str(self.totalAmount)) if self.totalAmount is not None else 0.0,
            "deliveryAddress": self.deliveryAddress if self.deliveryAddress is not None else "No Address",
            "paidAt": self.paidAt.isoformat() if self.paidAt is not None else None,
            "shippedAt": self.shippedAt.isoformat() if self.shippedAt is not None else None,
            "deliveredAt": self.deliveredAt.isoformat() if self.deliveredAt is not None else None,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None,
            "marketplace_customer_id": str(self.marketplace_customer_id) if self.marketplace_customer_id is not None else None,
            "delivery_address_id": str(self.delivery_address_id) if self.delivery_address_id is not None else None
        }
        if include_items:
            data["items"] = [item.to_dict() for item in self.items]
        return data


class PrescriptionStatus(Enum):
    """Status for uploaded prescriptions"""
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class Prescription(db.Model):
    """Prescription model for pharmacy order validation"""
    __tablename__ = "prescriptions"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    customer_id = Column(UUID(as_uuid=True), ForeignKey("marketplace_customers.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True)
    image_url = Column(String(255), nullable=False)
    status = Column(SQLEnum(PrescriptionStatus), nullable=False, default=PrescriptionStatus.PENDING, index=True)
    reviewed_by = Column(UUID(as_uuid=True), ForeignKey("staff_users.id", ondelete="SET NULL"), nullable=True)
    review_notes = Column(TEXT, nullable=True)
    date_created = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    date_reviewed = Column(DateTime(timezone=True), nullable=True)

    # Relationships
    tenant = relationship("Tenant", foreign_keys=[tenant_id], lazy="select")
    customer = relationship("MarketplaceCustomer", foreign_keys=[customer_id], lazy="select")
    order = relationship("Order", foreign_keys=[order_id], lazy="select")
    reviewer = relationship("StaffUser", foreign_keys=[reviewed_by], lazy="select")

    __table_args__ = (
        Index('ix_prescription_tenant_status', 'tenant_id', 'status'),
    )

    def to_dict(self):
        return {
            "id": str(self.id),
            "tenant_id": str(self.tenant_id) if self.tenant_id else None,
            "customer_id": str(self.customer_id) if self.customer_id else None,
            "order_id": str(self.order_id) if self.order_id else None,
            "image_url": self.image_url,
            "status": self.status.value if self.status else None,
            "reviewed_by": str(self.reviewed_by) if self.reviewed_by else None,
            "review_notes": self.review_notes,
            "date_created": self.date_created.isoformat() if self.date_created else None,
            "date_reviewed": self.date_reviewed.isoformat() if self.date_reviewed else None,
            "customer_name": f"{self.customer.first_name} {self.customer.last_name}" if self.customer else "Unknown Customer",
            "customer_email": self.customer.email if self.customer else "",
            "order_number": self.order.orderNumber if self.order else None
        }


class TransactionType(Enum):
    """Transaction types"""
    PAYMENT = "payment"
    REFUND = "refund"
    PAYOUT = "payout"
    SUBSCRIPTION = "subscription"
    FEE = "fee"


class TransactionStatus(Enum):
    """Transaction status"""
    PENDING = "pending"
    SUCCESS = "success"
    FAILED = "failed"
    REVERSED = "reversed"


class TransactionPaymentMethod(Enum):
    """Payment method used for a transaction (extends Paystack to include POS cash)"""
    CARD = "card"
    MOBILE_MONEY = "mobile_money"
    CASH = "cash"  # POS only — no Paystack involved


class Transaction(db.Model):
    """Transaction records for all money movements"""
    __tablename__ = "transactions"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    reference = Column(String(50), unique=True, nullable=False, index=True)
    
    orderID = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="SET NULL"), nullable=True, index=True)

    # ── HeadlessPOS: tenant scope ────────────────────────────────────────────
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    # payment_method: card/mobile_money for Paystack; cash for POS walk-in sales
    payment_method = Column(SQLEnum(TransactionPaymentMethod), nullable=True)
    # ────────────────────────────────────────────────────────────────────────

    type = Column(SQLEnum(TransactionType), nullable=False)
    status = Column(SQLEnum(TransactionStatus), nullable=False, default=TransactionStatus.PENDING)
    
    amount = Column(Numeric(12, 2), nullable=False)
    fee = Column(Numeric(10, 2), nullable=False, default=0)
    netAmount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="GHS")
    
    # Payment provider details
    provider = Column(String(50), nullable=True)  # paystack, momo, etc.
    providerReference = Column(String(100), nullable=True)
    providerResponse = Column(TEXT, nullable=True)  # JSON response
    
    # Metadata
    description = Column(TEXT, nullable=True)
    transactionData = Column(TEXT, nullable=True)  # JSON additional data
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateCompleted = Column(DateTime(timezone=True), nullable=True)
    
    # Relationships
    order = relationship("Order", back_populates="transactions")
    
    # Indexes
    __table_args__ = (
        Index('ix_transaction_status_type', 'status', 'type'),
        Index('ix_transaction_date', 'dateCreated'),
        # ── HeadlessPOS composite indexes (Section 11) ───────────────────────
        Index('ix_transaction_tenant_status', 'tenant_id', 'status'),
        Index('ix_transaction_tenant_created', 'tenant_id', 'dateCreated'),
        # ────────────────────────────────────────────────────────────────────
    )
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "reference": self.reference,
            "type": self.type.value if self.type is not None else None,
            "status": self.status.value if self.status is not None else None,
            "amount": float(str(self.amount)) if self.amount is not None else 0.0,
            "fee": float(str(self.fee)) if self.fee is not None else 0.0,
            "netAmount": float(str(self.netAmount)) if self.netAmount is not None else 0.0,
            "currency": self.currency,
            "provider": self.provider,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None
        }


class EscrowStatus(Enum):
    """Escrow status for buyer protection"""
    HOLDING = "holding"  # Funds held
    RELEASED = "released"  # Released to seller
    REFUNDED = "refunded"  # Refunded to buyer
    DISPUTED = "disputed"  # Under dispute


class Escrow(db.Model):
    """Escrow for buyer protection - holds funds until delivery confirmed"""
    __tablename__ = "escrows"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    orderID = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="SET NULL"), nullable=True, index=True)
    
    amount = Column(Numeric(12, 2), nullable=False)  # Total amount paid by buyer
    buyerFee = Column(Numeric(10, 2), nullable=False, default=0)  # 5% platform fee from buyer
    sellerCommission = Column(Numeric(10, 2), nullable=False, default=0)  # 5% commission from seller revenue
    platformFee = Column(Numeric(10, 2), nullable=False, default=0)  # Total: buyerFee + sellerCommission
    sellerAmount = Column(Numeric(12, 2), nullable=False)  # Amount to release to seller
    
    status = Column(SQLEnum(EscrowStatus), nullable=False, default=EscrowStatus.HOLDING)
    
    # Protection timeline
    holdUntil = Column(DateTime(timezone=True), nullable=True)  # Auto-release date (12hrs after delivery)
    releasedAt = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    order = relationship("Order", back_populates="escrow")
    store = relationship("Store", back_populates="escrows")
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "orderID": str(self.orderID) if self.orderID is not None else None,
            "amount": float(str(self.amount)) if self.amount is not None else 0.0,
            "buyerFee": float(str(self.buyerFee)) if self.buyerFee is not None else 0.0,
            "sellerCommission": float(str(self.sellerCommission)) if self.sellerCommission is not None else 0.0,
            "platformFee": float(str(self.platformFee)) if self.platformFee is not None else 0.0,
            "sellerAmount": float(str(self.sellerAmount)) if self.sellerAmount is not None else 0.0,
            "status": self.status.value if self.status is not None else None,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None,
            "holdUntil": self.holdUntil.isoformat() if self.holdUntil is not None else None,
            "releasedAt": self.releasedAt.isoformat() if self.releasedAt is not None else None
        }


class RevenueType(Enum):
    """Platform revenue types - separated for accounting"""
    BUYER_FEE = "buyer_fee"  # 5% platform fee from buyers
    SELLER_COMMISSION = "seller_commission"  # 5% commission from seller revenue
    SUBSCRIPTION = "subscription"  # Monthly subscription payments
    FEATURED_LISTING = "featured_listing"  # Featured product fees
    PROMOTION = "promotion"  # Promotional fees
    OTHER = "other"


class PlatformRevenue(db.Model):
    """
    Track all platform income separately by type.
    This separates subscription revenue from transaction-based fees.
    """
    __tablename__ = "platform_revenue"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    
    # Revenue type (subscription vs transaction fees)
    type = Column(SQLEnum(RevenueType), nullable=False, index=True)
    amount = Column(Numeric(12, 2), nullable=False)
    currency = Column(String(3), nullable=False, default="GHS")
    
    # Source references (only one will be set based on type)
    orderID = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="SET NULL"), nullable=True, index=True)
    subscriptionID = Column(UUID(as_uuid=True), ForeignKey("subscriptions.id", ondelete="SET NULL"), nullable=True, index=True)
    transactionID = Column(UUID(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True, index=True)
    
    # Description
    description = Column(String(255), nullable=True)
    
    # Status
    isSettled = Column(Boolean, nullable=False, default=False)  # Has been withdrawn/settled
    settledAt = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    # Indexes for efficient querying by type and date
    __table_args__ = (
        Index('ix_platform_revenue_type_date', 'type', 'dateCreated'),
        Index('ix_platform_revenue_settled', 'isSettled', 'dateCreated'),
    )
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "type": self.type.value if self.type is not None else None,
            "amount": float(str(self.amount)) if self.amount is not None else 0.0,
            "currency": self.currency,
            "orderID": str(self.orderID) if self.orderID is not None else None,
            "storeID": str(self.storeID) if self.storeID is not None else None,
            "subscriptionID": str(self.subscriptionID) if self.subscriptionID is not None else None,
            "description": self.description,
            "isSettled": self.isSettled,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None
        }


class NotificationType(Enum):
    """Notification types"""
    ORDER = "order"
    CHAT = "chat"
    PAYMENT = "payment"
    DISPUTE = "dispute"
    SYSTEM = "system"
    PROMO = "promo"
    REVIEW = "review"


class DisputeStatus(Enum):
    """Dispute status"""
    OPEN = "open"
    UNDER_REVIEW = "under_review"
    CLOSED = "closed" # closed by admin
    RESOLVED_BUYER = "resolved_buyer"  # Favor buyer
    RESOLVED_SELLER = "resolved_seller"  # Favor seller
    CANCELLED = "cancelled" # cancelled by buyer


class DisputeReason(Enum):
    """Dispute reasons"""
    NOT_RECEIVED = "not_received"
    NOT_AS_DESCRIBED = "not_as_described"
    DAMAGED = "damaged"
    WRONG_ITEM = "wrong_item"
    QUALITY_ISSUE = "quality_issue"
    OTHER = "other"


class Dispute(db.Model):
    """Buyer dispute system"""
    __tablename__ = "disputes"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    orderID = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    buyerID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    
    reason = Column(SQLEnum(DisputeReason), nullable=False)
    description = Column(TEXT, nullable=False)
    evidence = Column(JSON, nullable=True, default=[])  # Image URLs
    
    status = Column(SQLEnum(DisputeStatus), nullable=False, default=DisputeStatus.OPEN)
    
    # dispute assigned admins
    assignedTo = Column(UUID(as_uuid=True), ForeignKey("admins.id", ondelete="SET NULL"), nullable=True)
    assignedDate = Column(DateTime(timezone=True), nullable=True)
    
    # Resolution
    resolution = Column(TEXT, nullable=True)
    resolvedByID = Column(UUID(as_uuid=True), ForeignKey("admins.id", ondelete="SET NULL"), nullable=True)
    resolvedAt = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    order = relationship("Order", back_populates="dispute")
    buyer = relationship("User", foreign_keys=[buyerID], back_populates="disputes")
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "orderID": str(self.orderID) if self.orderID is not None else None,
            "reason": self.reason.value if self.reason is not None else None,
            "description": self.description,
            "evidence": self.evidence,
            "status": self.status.value if self.status is not None else None,
            "resolution": self.resolution,
            "resolvedAt": self.resolvedAt.isoformat() if self.resolvedAt is not None else None,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None
        }


class Wishlist(db.Model):
    """User wishlist"""
    __tablename__ = "wishlists"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    productID = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationships
    user = relationship("User", back_populates="wishlist")
    product = relationship("Product", back_populates="wishlist_items")
    
    __table_args__ = (
        Index('ix_wishlist_user_product', 'userID', 'productID', unique=True),
    )


class Review(db.Model):
    """Product and store reviews"""
    __tablename__ = "reviews"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    productID = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=True, index=True)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=True, index=True) # Normalization issue can be queried
    orderID = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True) # Can be queried
    
    rating = Column(Integer, nullable=False)
    title = Column(String(100), nullable=True)
    comment = Column(TEXT, nullable=True)
    images = Column(JSON, nullable=True, default=[])
    
    isVerifiedPurchase = Column(Boolean, nullable=False, default=False)
    isVisible = Column(Boolean, nullable=False, default=True)
    
    # Seller response
    sellerResponse = Column(TEXT, nullable=True)
    sellerResponseDate = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    user = relationship("User", back_populates="reviews")
    product = relationship("Product", back_populates="reviews")
    store = relationship("Store", back_populates="reviews")
    
    __table_args__ = (
        CheckConstraint('rating >= 1 AND rating <= 5', name='valid_rating'),
    )


class Notification(db.Model):
    """User notifications"""
    __tablename__ = "notifications"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)

    # ── HeadlessPOS: tenant scope ────────────────────────────────────────────
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    # ────────────────────────────────────────────────────────────────────────

    title = Column(String(100), nullable=False)
    message = Column(TEXT, nullable=False)
    type = Column(SQLEnum(NotificationType), nullable=False, default=NotificationType.SYSTEM)
    
    # Reference to related entity
    referenceType = Column(String(50), nullable=True)  # order, product, store, chat
    referenceID = Column(UUID(as_uuid=True), nullable=True)
    
    isRead = Column(Boolean, nullable=False, default=False)
    readAt = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationship
    user = relationship("User", back_populates="notifications")
    
    __table_args__ = (
        Index('ix_notification_user_read', 'userID', 'isRead'),
        # ── HeadlessPOS composite indexes (Section 11) ───────────────────────
        Index('ix_notification_tenant_read', 'tenant_id', 'isRead'),
        Index('ix_notification_tenant_created', 'tenant_id', 'dateCreated'),
        # ────────────────────────────────────────────────────────────────────
    )
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "title": self.title,
            "message": self.message,
            "type": self.type.value if self.type is not None else None,
            "referenceType": self.referenceType,
            "referenceID": str(self.referenceID) if self.referenceID is not None else None,
            "isRead": self.isRead,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None
        }


# ==================== WALLET SYSTEM ====================

class WalletTransactionType(Enum):
    """Wallet transaction types"""
    CREDIT = "credit"  # Money in (escrow release, refund reversal)
    DEBIT = "debit"  # Money out (withdrawal)
    HOLD = "hold"  # Pending credit (escrow not yet released)
    ADJUSTMENT = "adjustment"  # Admin adjustments


class WalletTransactionStatus(Enum):
    """Wallet transaction status"""
    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"
    REVERSED = "reversed"


class Wallet(db.Model):
    """
    Tenant Wallet - Accumulated earnings that can be withdrawn anytime.
    Like betting platforms, money accumulates here until the tenant withdraws.
    """
    __tablename__ = "wallets"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), unique=True, nullable=True, index=True)

    # ── HeadlessPOS: tenant scope ────────────────────────────────────────────
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=True, index=True)
    # ────────────────────────────────────────────────────────────────────────

    # Balances
    balance = Column(Numeric(14, 2), nullable=False, default=0)  # Available to withdraw
    pendingBalance = Column(Numeric(14, 2), nullable=False, default=0)  # Awaiting release
    
    # Lifetime stats
    totalEarnings = Column(Numeric(14, 2), nullable=False, default=0)
    totalWithdrawn = Column(Numeric(14, 2), nullable=False, default=0)
    totalCommission = Column(Numeric(14, 2), nullable=False, default=0)
    
    # Withdrawal limits
    minWithdrawal = Column(Numeric(10, 2), nullable=False, default=5.00)  # Min GHS 5
    dailyWithdrawalLimit = Column(Numeric(12, 2), nullable=False, default=10000.00)  # Daily limit
    
    # Status
    isActive = Column(Boolean, nullable=False, default=True)
    isFrozen = Column(Boolean, nullable=False, default=False)  # Admin can freeze for fraud
    frozenReason = Column(String(255), nullable=True)
    
    # Last activity
    lastCreditAt = Column(DateTime(timezone=True), nullable=True)
    lastWithdrawalAt = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    store = relationship("Store", backref="wallet", uselist=False)
    transactions = relationship("WalletTransaction", back_populates="wallet", lazy="dynamic")
    
    def to_dict(self, include_sensitive: bool = False):
        data = {
            "id": str(self.id),
            "balance": float(str(self.balance)) if self.balance is not None else 0.0,
            "pendingBalance": float(str(self.pendingBalance)) if self.pendingBalance is not None else 0.0,
            "totalAvailable": float(str(self.balance)) if self.balance is not None else 0.0,
            "minWithdrawal": float(str(self.minWithdrawal)) if self.minWithdrawal is not None else 0.0,
            "isActive": self.isActive,
            "isFrozen": self.isFrozen
        }
        if include_sensitive:
            data.update({
                "totalEarnings": float(str(self.totalEarnings)) if self.totalEarnings is not None else 0.0,
                "totalWithdrawn": float(str(self.totalWithdrawn)) if self.totalWithdrawn is not None else 0.0,
                "totalCommission": float(str(self.totalCommission)) if self.totalCommission is not None else 0.0,
                "dailyWithdrawalLimit": float(str(self.dailyWithdrawalLimit)) if self.dailyWithdrawalLimit is not None else 0.0,
                "lastWithdrawalAt": self.lastWithdrawalAt.isoformat() if self.lastWithdrawalAt is not None else None
            })
        return data
    
    def can_withdraw(self, amount) -> dict:
        """Check if withdrawal is possible"""
        from decimal import Decimal
        amount = Decimal(str(amount))
        
        if self.isFrozen is True:
            return {"allowed": False, "reason": "Wallet is frozen. Contact support."}
        
        if self.isActive is not True:
            return {"allowed": False, "reason": "Wallet is not active."}
        
        if self.minWithdrawal is not None and bool(amount < self.minWithdrawal):
            return {"allowed": False, "reason": f"Minimum withdrawal is GHS {self.minWithdrawal}"}
        
        if self.balance is not None and bool(amount > self.balance):
            return {"allowed": False, "reason": f"Insufficient balance. Available: GHS {self.balance}"}
        
        # Check daily limit (sum of today's withdrawals)
        from datetime import datetime, timedelta
        from sqlalchemy import func as sqlfunc
        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        
        today_withdrawn = db.session.query(
            sqlfunc.coalesce(sqlfunc.sum(WalletTransaction.amount), 0)
        ).filter(
            WalletTransaction.walletID == self.id,
            WalletTransaction.type == WalletTransactionType.DEBIT,
            WalletTransaction.status == WalletTransactionStatus.COMPLETED,
            WalletTransaction.dateCreated >= today_start
        ).scalar()
        
        if self.dailyWithdrawalLimit is not None and (today_withdrawn + amount) > self.dailyWithdrawalLimit:
            remaining = self.dailyWithdrawalLimit - today_withdrawn
            return {
                "allowed": False, 
                "reason": f"Daily limit exceeded. Remaining today: GHS {remaining}"
            }
        
        return {"allowed": True, "reason": "OK"}


class WalletTransaction(db.Model):
    """
    Individual wallet transactions - credits and debits.
    Provides full audit trail like bank statements.
    """
    __tablename__ = "wallet_transactions"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    walletID = Column(UUID(as_uuid=True), ForeignKey("wallets.id", ondelete="CASCADE"), nullable=False, index=True)

    # ── HeadlessPOS: tenant scope ────────────────────────────────────────────
    tenant_id = Column(UUID(as_uuid=True), ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    # ────────────────────────────────────────────────────────────────────────

    # Transaction details
    type = Column(SQLEnum(WalletTransactionType), nullable=False, index=True)
    status = Column(SQLEnum(WalletTransactionStatus), nullable=False, default=WalletTransactionStatus.PENDING)
    amount = Column(Numeric(12, 2), nullable=False)
    
    # Balance snapshot after transaction
    balanceAfter = Column(Numeric(14, 2), nullable=False)
    
    # Reference to source (order, escrow, withdrawal, etc.)
    referenceType = Column(String(50), nullable=True)  # order, escrow, withdrawal, adjustment
    referenceID = Column(UUID(as_uuid=True), nullable=True)
    
    # For withdrawals - link to payout account and transfer
    accountID = Column(UUID(as_uuid=True), ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    transferReference = Column(String(100), nullable=True)  # Paystack transfer reference
    transferCode = Column(String(100), nullable=True)  # Paystack transfer code
    
    # Description
    description = Column(String(255), nullable=False)
    note = Column(TEXT, nullable=True)  # Admin notes or failure reason
    
    # Timestamps
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    completedAt = Column(DateTime(timezone=True), nullable=True)
    
    # Relationships
    wallet = relationship("Wallet", back_populates="transactions")
    account = relationship("Account")
    
    __table_args__ = (
        Index('ix_wallet_tx_wallet_type', 'walletID', 'type'),
        Index('ix_wallet_tx_status', 'status'),
        Index('ix_wallet_tx_date', 'dateCreated'),
        Index('ix_wallet_tx_reference', 'referenceType', 'referenceID'),
        # ── HeadlessPOS composite indexes (Section 11) ───────────────────────
        Index('ix_wallet_tx_tenant_created', 'tenant_id', 'dateCreated'),
        # ────────────────────────────────────────────────────────────────────
    )
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "type": self.type.value,
            "status": self.status.value,
            "amount": float(str(self.amount)),
            "balanceAfter": float(str(self.balanceAfter)),
            "description": self.description,
            "referenceType": self.referenceType,
            "referenceID": str(self.referenceID) if self.referenceID is not None else None,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None,
            "completedAt": self.completedAt.isoformat() if self.completedAt is not None else None
        }


class ProductView(db.Model):
    """
    Track product views for analytics
    Records unique views per user/IP with throttling
    """
    __tablename__ = "product_views"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    productID = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    ipAddress = Column(String(45), nullable=True)  # IPv6 can be up to 45 chars
    userAgent = Column(String(500), nullable=True)
    referrer = Column(String(500), nullable=True)
    
    # Timestamps
    viewedAt = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    
    # Relationships
    product = relationship("Product", backref="views")
    user = relationship("User", backref="product_views")
    
    __table_args__ = (
        Index('ix_product_view_product_date', 'productID', 'viewedAt'),
        Index('ix_product_view_user_product', 'userID', 'productID'),
    )
    
    def __repr__(self):
        return f'<ProductView {self.productID}>'
