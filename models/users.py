"""
Campuzon User Models
Enhanced user models with proper relationships and security features
"""
from __future__ import annotations
import uuid
from enum import Enum
from sqlalchemy import Boolean, Column, String, DateTime, ForeignKey, TEXT, Index, Enum as SQLEnum, LargeBinary
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class UserRole(Enum):
    """User roles for access control"""
    STUDENT = "student"
    SELLER = "seller"



class User(db.Model):
    """User model with enhanced security and tracking"""
    __tablename__ = "users"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    firstName = Column(String(50), nullable=False, index=True)
    lastName = Column(String(50), nullable=False)
    displayName = Column(String(50), nullable=True)
    email = Column(String(100), unique=True, nullable=False, index=True)
    phoneNumber = Column(String(20), unique=True, nullable=False, index=True)  # Required for all users (security)
    hPassword = Column(String(255), nullable=True)  # Nullable for OAuth users
    profileImage = Column(String(255), nullable=True)
    
    # OAuth/Social Login
    authProvider = Column(String(20), nullable=True, index=True)  # 'google', 'apple', or null for email
    authProviderID = Column(String(255), nullable=True, index=True)  # Provider's user ID
    
    # Flags
    role = Column(SQLEnum(UserRole), nullable=False, default=UserRole.STUDENT)
    isOwner = Column(Boolean, nullable=False, default=False)
    isActive = Column(Boolean, nullable=False, default=True)
    isVerified = Column(Boolean, nullable=False, default=False)
    isSuspended = Column(Boolean, nullable=False, default=False)
    
    # Security
    emailVerified = Column(Boolean, nullable=False, default=False)
    phoneVerified = Column(Boolean, nullable=False, default=False)
    twoFactorEnabled = Column(Boolean, nullable=False, default=False)
    totpSecretEncrypted = Column(LargeBinary, nullable=True)  # Fernet-encrypted TOTP secret key
    lastLogin = Column(DateTime(timezone=True), nullable=True) # Normalization issue
    lastPasswordChange = Column(DateTime(timezone=True), server_default=func.now())
    
    # Push Notifications (FCM)
    fcmTokens = Column(TEXT, nullable=True)  # JSON array of FCM device tokens
    
    # Foreign Keys — campus delivery fields removed (HeadlessPOS Step 4)
    
    # Timestamps
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    activities = relationship("UserActivity", back_populates="user", lazy="dynamic")
    wishlist = relationship("Wishlist", back_populates="user", lazy="dynamic")
    orders = relationship("Order", back_populates="user", lazy="dynamic")
    reviews = relationship("Review", back_populates="user", lazy="dynamic")
    sent_messages = relationship("ChatMessage", foreign_keys="ChatMessage.senderID", back_populates="sender", lazy="dynamic")
    disputes = relationship("Dispute", foreign_keys="Dispute.buyerID", back_populates="buyer", lazy="dynamic")
    notifications = relationship("Notification", back_populates="user", lazy="dynamic")
    payment_methods = relationship("PaymentMethod", back_populates="user", lazy="dynamic", cascade="all, delete-orphan")
    
    # Composite indexes
    __table_args__ = (
        Index('ix_user_active_verified', 'isActive', 'isVerified'),
    )
    
    def __repr__(self):
        return f'<User {self.displayName or self.email}>'
    
    def to_dict(self, include_sensitive: bool = False):
        data = {
            "id": str(self.id),
            "firstName": self.firstName,
            "lastName": self.lastName,
            "displayName": self.displayName,
            "profileImage": self.profileImage,
            "isOwner": self.isOwner,
            "isVerified": self.isVerified,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None,
        }
        if include_sensitive:
            data.update({
                "email": self.email,
                "phoneNumber": self.phoneNumber,
                "emailVerified": self.emailVerified,
                "phoneVerified": self.phoneVerified,
                "twoFactorEnabled": self.twoFactorEnabled,
                "isActive": self.isActive,
                "isSuspended": self.isSuspended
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


class UserActivity(db.Model):
    """Track user activities for security and analytics"""
    __tablename__ = "user_activities"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(100), nullable=False, index=True)
    description = Column(TEXT, nullable=True)
    ipAddress = Column(String(45), nullable=True)
    userAgent = Column(String(255), nullable=True)
    activityData = Column(TEXT, nullable=True)  # JSON string for additional data
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    # Relationship
    user = relationship("User", back_populates="activities")
    
    # Index for efficient activity lookups
    __table_args__ = (
        Index('ix_activity_user_date', 'userID', 'dateCreated'),
    )
    
    def __repr__(self):
        return f'<UserActivity {self.action}>'


class UserSession(db.Model):
    """Track active user sessions for security"""
    __tablename__ = "user_sessions"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    tokenJTI = Column(String(64), unique=True, nullable=False, index=True)
    deviceInfo = Column(String(255), nullable=True)
    ipAddress = Column(String(45), nullable=True)
    isActive = Column(Boolean, nullable=False, default=True)
    expiresAt = Column(DateTime(timezone=True), nullable=False)
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    lastUsed = Column(DateTime(timezone=True), server_default=func.now())
    
    def __repr__(self):
        return f'<UserSession {self.tokenJTI[:8]}...>'


class PaymentMethod(db.Model):
    """Saved mobile money payment methods for users (checkout convenience)"""
    __tablename__ = "payment_methods"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    type = Column(String(30), nullable=False, default="mobile_money")  # currently only mobile_money
    provider = Column(String(30), nullable=False)   # mtn | vodafone | airteltigo
    providerName = Column(String(60), nullable=False)  # Human-readable name
    phoneNumber = Column(String(20), nullable=False)   # Full phone number
    last4 = Column(String(4), nullable=False)           # Last 4 digits for display

    isDefault = Column(Boolean, nullable=False, default=False)

    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())

    # Relationship
    user = relationship("User", back_populates="payment_methods")

    __table_args__ = (
        Index('ix_payment_method_user', 'userID', 'isDefault'),
    )

    def __repr__(self):
        return f'<PaymentMethod {self.providerName} •••• {self.last4}>'

    def to_dict(self):
        return {
            "id": str(self.id),
            "type": self.type,
            "provider": self.provider,
            "providerName": self.providerName,
            "phoneNumber": self.phoneNumber,
            "last4": self.last4,
            "isDefault": self.isDefault,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated else None,
        }
