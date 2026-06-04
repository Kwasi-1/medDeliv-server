"""
Campuzon Chat Models
Real-time messaging between buyers and sellers
"""
from __future__ import annotations
import uuid
from enum import Enum
from typing import Any
from sqlalchemy import Boolean, Column, DateTime, ForeignKey, TEXT, String, Index, Integer
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.sql import func
from sqlalchemy.orm import relationship

from helpers.extensions.database import db


class ConversationType(Enum):
    """Types of conversations"""
    ORDER = "order"  # Order-related conversation
    INQUIRY = "inquiry"  # Pre-purchase inquiry
    SUPPORT = "support"  # Support conversation


class MessageType(Enum):
    """Types of messages"""
    TEXT = "text"
    IMAGE = "image"
    SYSTEM = "system"  # System-generated messages


class Conversation(db.Model):
    """Conversation between buyer and seller about a specific product"""
    __tablename__ = "conversations"

    def __init__(self, **kwargs: Any) -> None:
        super().__init__(**kwargs)
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    
    # Participants
    buyerID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    storeID = Column(UUID(as_uuid=True), ForeignKey("stores.id", ondelete="CASCADE"), nullable=False, index=True)
    
    # Product reference - conversations are tied to a specific product
    productID = Column(UUID(as_uuid=True), ForeignKey("products.id", ondelete="SET NULL"), nullable=True, index=True)
    
    # Optional order reference (set when buyer purchases)
    orderID = Column(UUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), nullable=True, index=True)
    
    type = Column(String(20), nullable=False, default="inquiry")
    subject = Column(String(200), nullable=True)
    
    # Status
    isActive = Column(Boolean, nullable=False, default=True)
    isBuyerArchived = Column(Boolean, nullable=False, default=False)
    isSellerArchived = Column(Boolean, nullable=False, default=False)
    
    # Last activity tracking
    lastMessageAt = Column(DateTime(timezone=True), server_default=func.now())
    buyerLastReadAt = Column(DateTime(timezone=True), nullable=True)
    sellerLastReadAt = Column(DateTime(timezone=True), nullable=True)
    
    # Unread counts
    buyerUnreadCount = Column(Integer, nullable=False, default=0)
    sellerUnreadCount = Column(Integer, nullable=False, default=0)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    buyer = relationship("User", backref="buyer_conversations", lazy="selectin")
    store = relationship("Store", backref="conversations", lazy="selectin")
    product = relationship("Product", backref="conversations")
    order = relationship("Order", backref="conversation")
    messages = relationship("ChatMessage", back_populates="conversation", lazy="dynamic", order_by="ChatMessage.dateCreated")
    latest_message = db.relationship('ChatMessage',primaryjoin="and_(Conversation.id==ChatMessage.conversationID)", order_by="desc(ChatMessage.dateCreated)", viewonly=True, uselist=False)
        
    @property
    def last_message_relationship(self):
        return self.messages.order_by(ChatMessage.dateCreated.desc()).first()
    # Indexes
    __table_args__ = (
        Index('ix_conversation_buyer_active', 'buyerID', 'isActive'),
        Index('ix_conversation_store_active', 'storeID', 'isActive'),
        Index('ix_conversation_product', 'productID', 'isActive'),
        Index('ix_conversation_buyer_product', 'buyerID', 'productID'),
        Index('ix_conversation_last_message', 'lastMessageAt'),
    )
    
    def __repr__(self):
        return f'<Conversation {self.id}>'
    
    def to_dict(self, include_messages: bool = False, include_last_message: bool = True):
        data = {
            "id": str(self.id),
            "buyerID": str(self.buyerID),
            "storeID": str(self.storeID),
            "productID": str(self.productID) if self.productID is not None else None,
            "orderID": str(self.orderID) if self.orderID is not None else None,
            "type": self.type,
            "subject": self.subject,
            "isActive": self.isActive,
            "buyerUnreadCount": self.buyerUnreadCount,
            "sellerUnreadCount": self.sellerUnreadCount,
            "lastMessageAt": self.lastMessageAt.isoformat() if self.lastMessageAt is not None else None,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None
        }
        
        # Include product info if available
        if self.product:
            data["product"] = {
                "id": str(self.product.id),
                "name": self.product.name,
                "price": float(self.product.price),
                "thumbnail": self.product.thumbnail or (self.product.images[0] if self.product.images else None)
            }
        
        # Include store info
        if self.store:
            data["store"] = {
                "id": str(self.store.id),
                "name": self.store.storeName,
                "logo": self.store.logo
            }
        
        if include_last_message:
        # This will now use the eagerly loaded object instead of firing a new query
            data["lastMessage"] = self.last_message_relationship.to_dict() if self.last_message_relationship else None
        
        if include_messages:
            data["messages"] = [msg.to_dict() for msg in self.messages.limit(50)]
        
        return data
    
    def mark_read_by_buyer(self):
        """Mark conversation as read by buyer"""
        self.buyerUnreadCount = 0
        self.buyerLastReadAt = func.now()
        db.session.commit()
    
    def mark_read_by_seller(self):
        """Mark conversation as read by seller"""
        self.sellerUnreadCount = 0
        self.sellerLastReadAt = func.now()
        db.session.commit()


class ChatMessage(db.Model):
    """Individual chat messages"""
    __tablename__ = "chat_messages"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, index=True)
    conversationID = Column(UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    senderID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    
    # Message content
    content = Column(TEXT, nullable=False)
    messageType = Column(String(20), nullable=False, default="text")
    
    # For image/file messages
    attachments = Column(TEXT, nullable=True)  # JSON array of attachment URLs
    
    # Status
    isRead = Column(Boolean, nullable=False, default=False)
    readAt = Column(DateTime(timezone=True), nullable=True)
    isDeleted = Column(Boolean, nullable=False, default=False)
    deletedAt = Column(DateTime(timezone=True), nullable=True)
    
    # System message flag
    isSystemMessage = Column(Boolean, nullable=False, default=False)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    dateUpdated = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    
    # Relationships
    conversation = relationship("Conversation", back_populates="messages")
    sender = relationship("User", foreign_keys=[senderID], back_populates="sent_messages", lazy="joined")
    
    # Indexes for efficient message retrieval
    __table_args__ = (
        Index('ix_message_conversation_date', 'conversationID', 'dateCreated'),
        Index('ix_message_sender', 'senderID', 'dateCreated'),
    )
    
    def __repr__(self):
        return f'<ChatMessage {self.id}>'
    
    def to_dict(self, include_sender: bool = True):
        data = {
            "id": str(self.id),
            "conversationID": str(self.conversationID),
            "senderID": str(self.senderID) if self.senderID is not None else None,
            "content": self.content if not bool(self.isDeleted) else "[Message deleted]",
            "messageType": self.messageType,
            "attachments": self.attachments,
            "isRead": self.isRead,
            "isSystemMessage": self.isSystemMessage,
            "isDeleted": self.isDeleted,
            "dateCreated": self.dateCreated.isoformat() if self.dateCreated is not None else None
        }
        
        if include_sender and self.sender and not bool(self.isSystemMessage):
            data["sender"] = {
                "id": str(self.sender.id),
                "displayName": self.sender.displayName or f"{self.sender.firstName} {self.sender.lastName[0]}.",
                "profileImage": self.sender.profileImage
            }
        
        return data
    
    def mark_as_read(self):
        """Mark message as read"""
        if not bool(self.isRead):
            self.isRead = True
            self.readAt = func.now()
            db.session.commit()
    
    def soft_delete(self):
        """Soft delete the message"""
        self.isDeleted = True
        self.deletedAt = func.now()
        db.session.commit()


class ChatNotification(db.Model):
    """Real-time chat notifications (for push/websocket)"""
    __tablename__ = "chat_notifications"
    
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    userID = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    conversationID = Column(UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False)
    messageID = Column(UUID(as_uuid=True), ForeignKey("chat_messages.id", ondelete="CASCADE"), nullable=False)
    
    isDelivered = Column(Boolean, nullable=False, default=False)
    deliveredAt = Column(DateTime(timezone=True), nullable=True)
    
    dateCreated = Column(DateTime(timezone=True), server_default=func.now())
    
    __table_args__ = (
        Index('ix_chat_notif_user', 'userID', 'isDelivered'),
    )
