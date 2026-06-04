"""
Campuzon Store Models
Store, Account, and Subscription management
"""
from __future__ import annotations
import uuid
from enum import Enum
from typing import Any
from sqlalchemy import Boolean, Column, DateTime, String, Enum as SQLEnum, ForeignKey, TEXT, Numeric, Index, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class AccountType(Enum):
    """Payment account types"""
    MOBILE_MONEY = "mobile_money"
    BANK = "bank"


class StoreStatus(Enum):
    """Store status for moderation"""
    PENDING = "pending"
    ACTIVE = "active"
    REJECTED = "rejected"
    SUSPENDED = "suspended"
    CLOSED = "closed"


class Account(db.Model):
    """Payment/Payout accounts for stores"""
    __tablename__ = "accounts"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    number = Column(String(30), nullable=False)
    provider = Column(String(50), nullable=False)  # MTN, VODAFONE, bank code, etc.
    type = Column(SQLEnum(AccountType), nullable=False)
    recipientCode = Column(String(100), nullable=True)  # Paystack transfer recipient code
    isDefault = Column(Boolean, nullable=False, default=False)
    isVerified = Column(Boolean, nullable=False, default=False)
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationship
    store = relationship("Store", back_populates="accounts")
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "name": self.name,
            "number": str(self.number)[-4:].rjust(len(str(self.number)), '*'),
            "provider": self.provider,
            "type": self.type.value,
            "isDefault": self.isDefault,
            "isVerified": self.isVerified
        }


class Store(db.Model):
    """Store model for sellers"""
    __tablename__ = "stores"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    ownerID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    storeName = Column(String(100), unique=True, nullable=False, index=True)
    storeSlug = Column(String(100), unique=True, nullable=False, index=True)
    description = Column(TEXT, nullable=True)
    logo = Column(String(255), nullable=True)
    banner = Column(String(255), nullable=True)
    email = Column(String(100), nullable=False, index=True)
    phoneNumber = Column(String(20), nullable=False, index=True)
    additionalNumber = Column(String(20), nullable=True)
    
    # Status and verification
    status = Column(SQLEnum(StoreStatus), nullable=False, default=StoreStatus.PENDING)
    isVerified = Column(Boolean, nullable=False, default=False)
    
    # Approval tracking (by admin, not user)
    approvedAt = Column(DateTime(timezone=True), nullable=True)
    approvedBy = Column(UUID(as_uuid=True), ForeignKey("admins.id", ondelete="SET NULL"), nullable=True)
    
    # Settings
    autoPayout = Column(Boolean, nullable=False, default=False)
    autoConfirmDelivery = Column(Boolean, nullable=False, default=True)
    notifyOnOrder = Column(Boolean, nullable=False, default=True)
    autoAcceptOrders = Column(Boolean, nullable=False, default=True)

    # Auto chat responder settings
    autoResponderEnabled = Column(Boolean, nullable=False, default=False)
    autoResponderName = Column(String(50), nullable=True)
    autoResponderConfig = Column(TEXT, nullable=True)  # JSON string with negotiation & knowledge settings
    
    # Location — campus fields removed (HeadlessPOS Step 4)
    
    # Analytics
    totalSales = Column(Numeric(12, 2), nullable=False, default=0)
    productCount = Column(Integer, nullable=False, default=0)
    totalOrders = Column(Integer, nullable=False, default=0)
    rating = Column(Numeric(2, 1), nullable=True)
    
    # Timestamps
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    owner = relationship("User", backref="stores")
    accounts = relationship("Account", back_populates="store", lazy="dynamic")
    products = relationship("Product", back_populates="store", lazy="dynamic")
    orders = relationship("Order", back_populates="store", lazy="dynamic")
    reviews = relationship("Review", back_populates="store", lazy="dynamic")
    subscriptions = relationship("Subscription", back_populates="store", lazy="dynamic")
    escrows = relationship("Escrow", back_populates="store", lazy="dynamic")
    
    # Indexes
    __table_args__ = (
        Index('ix_store_active', 'status', 'isVerified', 'autoAcceptOrders'),
    )
    
    def __repr__(self):
        return f'<Store {self.storeName}>'
    
    def to_dict(self, include_sensitive: bool = False):
        data = {
            "id": str(self.id),
            "storeName": self.storeName,
            "storeSlug": self.storeSlug,
            "description": self.description,
            "logo": self.logo,
            "banner": self.banner,
            "status": self.status.value if self.status is not None else None,
            "isVerified": self.isVerified,
            "rating": float(str(self.rating)) if self.rating is not None else None,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None,
            "autoResponderEnabled": self.autoResponderEnabled,
            "autoResponderName": self.autoResponderName,
            "autoAcceptOrders": self.autoAcceptOrders
        }
        if include_sensitive:
            data.update({
                "email": self.email,
                "phoneNumber": self.phoneNumber,
                "totalSales": float(str(self.totalSales)) if self.totalSales is not None else 0,
                "totalOrders": self.totalOrders
            })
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


class SubscriptionPlan(Enum):
    """Subscription plans for stores"""
    FREE = "free"
    BASIC = "basic"
    PREMIUM = "premium"
    ENTERPRISE = "enterprise"


class Subscription(db.Model):
    """Store subscription management"""
    __tablename__ = "subscriptions"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    plan = Column(SQLEnum(SubscriptionPlan), nullable=False, default=SubscriptionPlan.FREE)
    transactionID = Column(UUID(as_uuid=True), ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True) # normalization issue
    
    # Subscription period
    startsAt = Column(DateTime(timezone=True), server_default=func.now())
    expiresAt = Column(DateTime(timezone=True), nullable=True)
    isActive = Column(Boolean, nullable=False, default=True)
    autoRenew = Column(Boolean, nullable=False, default=False)
    
    # Payment tracking
    paymentReference = Column(String(100), nullable=True, index=True)
    amount = Column(Numeric(10, 2), nullable=True)  # Subscription amount paid
    
    # Plan limits
    productLimit = Column(Integer, nullable=False, default=10)
    featuredProductLimit = Column(Integer, nullable=False, default=0)  # Featured product limit
    featureFlags = Column(TEXT, nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationship
    store = relationship("Store", back_populates="subscriptions")
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "plan": self.plan.value,
            "startsAt": self.startsAt.isoformat() if self.startsAt is not None else None,
            "expiresAt": self.expiresAt.isoformat() if self.expiresAt is not None else None,
            "isActive": self.isActive,
            "autoRenew": self.autoRenew,
            "productLimit": self.productLimit,
            "featuredProductLimit": self.featuredProductLimit,
            "amount": float(str(self.amount)) if self.amount is not None else None
        }
    
    def is_expired(self):
        """Check if subscription has expired"""
        from datetime import datetime,timezone
        if not self.expiresAt:
            return False
        return self.expiresAt <= datetime.now(timezone.utc)
    
    def check_and_expire(self):
        """Check and handle subscription expiry. Returns True if was expired and updated."""
        if bool(self.isActive) and bool(self.is_expired()):
            self.isActive = False
            return True
        return False
    
    @classmethod
    def expire_subscriptions(cls, store_id=None):
        """
            Expire all subscriptions past their expiry date.
            Optionally filter by store_id.
            Returns list of expired subscription info with store details.
        """
        from datetime import datetime
        from helpers.extensions.database import db
        
        now = datetime.utcnow()
        query = cls.query.filter(
            cls.isActive == True,  # noqa: E712  # type: ignore[arg-type]
            cls.expiresAt.isnot(None),
            cls.expiresAt <= now
        )
        
        if store_id:
            query = query.filter(cls.storeID == store_id)
        
        expired_subs = query.all()
        expired_info = []
        
        for sub in expired_subs:
            sub.isActive = False
            expired_info.append({
                "subscriptionId": str(sub.id),
                "storeId": str(sub.storeID),
                "plan": sub.plan.value,
                "expiredAt": sub.expiresAt.isoformat() if sub.expiresAt else None
            })
        
        if expired_info:
            db.session.commit()
        
        return expired_info
    
    @classmethod
    def get_expiring_soon(cls, days=7, store_id=None):
        """
        Get subscriptions expiring within specified days.
        Useful for sending reminders.
        """
        from datetime import datetime, timedelta, timezone
        
        now = datetime.utcnow()
        future = now + timedelta(days=days)
        
        query = cls.query.filter(
            cls.isActive == True,  # noqa: E712  # type: ignore[arg-type]
            cls.expiresAt.isnot(None),
            cls.expiresAt > now,
            cls.expiresAt <= future
        )
        
        if store_id:
            query = query.filter(cls.storeID == store_id)
        
        return query.all()
