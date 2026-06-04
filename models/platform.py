"""
Campuzon Admin Models
Admin management and system configuration
"""
from __future__ import annotations
import uuid
from enum import Enum
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, TEXT, String, Index, Integer, Numeric
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class PlatformAdminRole(Enum):
    """Admin roles with different permissions"""
    SUPER_ADMIN = "super_admin"
    ADMIN = "admin"
    MODERATOR = "moderator"
    SUPPORT = "support"
    FINANCE = "finance"


class PlatformAdmin(db.Model):
    """Admin users separate from regular users for security"""
    __tablename__ = "admins"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    email = Column(String(100), unique=True, nullable=False, index=True)
    hPassword = Column(String(255), nullable=False)
    firstName = Column(String(50), nullable=False)
    lastName = Column(String(50), nullable=False)
    
    role = Column(String(50), nullable=False, default=PlatformAdminRole.MODERATOR.value)
    permissions = Column(TEXT, nullable=True)
    
    isActive = Column(Boolean, nullable=False, default=True)
    isSuperAdmin = Column(Boolean, nullable=False, default=False) #kinda looks fonky
    
    lastLogin = Column(DateTime(timezone=True), nullable=True)
    lastPasswordChange = Column(DateTime(timezone=True), server_default=func.now())
    twoFactorEnabled = Column(Boolean, nullable=False, default=True)
    twoFactorSecret = Column(String(100), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    activities = relationship("PlatformAdminActivity", back_populates="admin", lazy="dynamic")
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "email": self.email,
            "firstName": self.firstName,
            "lastName": self.lastName,
            "role": self.role,
            "isActive": self.isActive,
            "isSuperAdmin": self.isSuperAdmin, #should be taken out
            "lastLogin": self.lastLogin.isoformat() if bool(self.lastLogin) else None
        }


class PlatformAdminActivity(db.Model):
    """Track admin actions for audit trail"""
    __tablename__ = "admin_activities"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    platformAdminID = Column(UUID(as_uuid=True), ForeignKey("admins.id", ondelete="CASCADE"), nullable=False, index=True)
    
    action = Column(String(100), nullable=False, index=True)
    description = Column(TEXT, nullable=True)
    
    targetType = Column(String(50), nullable=True)
    targetID = Column(UUID(as_uuid=True), nullable=True)
    
    ipAddress = Column(String(45), nullable=True)
    userAgent = Column(String(255), nullable=True)
    requestData = Column(TEXT, nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    admin = relationship("PlatformAdmin", back_populates="activities")
    
    __table_args__ = (
        Index('ix_admin_activity_date', 'platformAdminID', 'dateCreated'),
        Index('ix_admin_activity_action', 'action', 'dateCreated'),
    )


class SystemSetting(db.Model):
    """System-wide configuration settings"""
    __tablename__ = "system_settings"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(100), unique=True, nullable=False, index=True)
    value = Column(TEXT, nullable=False)
    valueType = Column(String(20), nullable=False, default="string")
    description = Column(TEXT, nullable=True)
    isPublic = Column(Boolean, nullable=False, default=False)
    
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    updatedByID = Column(UUID(as_uuid=True), ForeignKey("admins.id", ondelete="SET NULL"), nullable=True)


class PlatformFee(db.Model):
    """Platform fee configuration"""
    __tablename__ = "platform_fees"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(String(100), nullable=False)
    feeType = Column(String(20), nullable=False)
    value = Column(Numeric(10, 4), nullable=False)
    minAmount = Column(Numeric(10, 2), nullable=True)
    maxAmount = Column(Numeric(10, 2), nullable=True)
    
    appliesTo = Column(String(50), nullable=False)
    isActive = Column(Boolean, nullable=False, default=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class Report(db.Model):
    """User reports for moderation"""
    __tablename__ = "reports"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    reporterID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    
    targetType = Column(String(50), nullable=False)
    targetID = Column(UUID(as_uuid=True), nullable=False, index=True)
    
    reason = Column(String(100), nullable=False)
    description = Column(TEXT, nullable=True)
    evidence = Column(TEXT, nullable=True)
    
    status = Column(String(20), nullable=False, default="pending")
    
    resolvedByID = Column(UUID(as_uuid=True), ForeignKey("admins.id", ondelete="SET NULL"), nullable=True)
    resolution = Column(TEXT, nullable=True)
    actionTaken = Column(String(100), nullable=True)
    resolvedAt = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    __table_args__ = (
        Index('ix_report_status', 'status', 'dateCreated'),
        Index('ix_report_target', 'targetType', 'targetID'),
    )


class Banner(db.Model):
    """Promotional banners"""
    __tablename__ = "banners"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    title = Column(String(100), nullable=False)
    imageUrl = Column(String(255), nullable=False)
    linkUrl = Column(String(255), nullable=True)
    position = Column(String(50), nullable=False, default="home")
    
    displayOrder = Column(Integer, nullable=False, default=0)
    isActive = Column(Boolean, nullable=False, default=True)
    
    startDate = Column(DateTime(timezone=True), nullable=True)
    endDate = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())


class PromoCode(db.Model):
    """Promotional codes/coupons"""
    __tablename__ = "promo_codes"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    code = Column(String(50), unique=True, nullable=False, index=True)
    description = Column(TEXT, nullable=True)
    
    discountType = Column(String(20), nullable=False)
    discountValue = Column(Numeric(10, 2), nullable=False)
    minOrderAmount = Column(Numeric(10, 2), nullable=True)
    maxDiscountAmount = Column(Numeric(10, 2), nullable=True)
    
    usageLimit = Column(Integer, nullable=True)
    usedCount = Column(Integer, nullable=False, default=0)
    perUserLimit = Column(Integer, nullable=False, default=1)
    
    isActive = Column(Boolean, nullable=False, default=True)
    startDate = Column(DateTime(timezone=True), nullable=True)
    endDate = Column(DateTime(timezone=True), nullable=True)
    
    applicableCategories = Column(TEXT, nullable=True)
    applicableStores = Column(TEXT, nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    def to_dict(self):
        return {
            "id": str(self.id),
            "code": self.code,
            "description": self.description,
            "discountType": self.discountType,
            "discountValue": float(str(self.discountValue)),
            "minOrderAmount": float(str(self.minOrderAmount)) if self.minOrderAmount is not None else None,
            "isActive": self.isActive
        }


class PromoCodeUsage(db.Model):
    """Track promo code usage"""
    __tablename__ = "promo_code_usage"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    promoCodeID = Column(UUID(as_uuid=True), ForeignKey("promo_codes.id", ondelete="CASCADE"), nullable=False, index=True)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    orderID = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True)
    
    discountAmount = Column(Numeric(10, 2), nullable=False)
    dateUsed = Column(DateTime(timezone=True), server_default=func.now())
    
    __table_args__ = (
        Index('ix_promo_usage_user', 'promoCodeID', 'userID'),
    )
