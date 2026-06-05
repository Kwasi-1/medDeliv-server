"""
Campuzon Models
All database models for the application
"""
from .users import (
    User,
    UserRole,
    UserActivity,
    UserSession
)

from .store import (
    Store,
    StoreStatus,
    Account,
    AccountType,
    Subscription,
    SubscriptionPlan
)

from .operations import (
    Product,
    ProductStatus,
    Category,
    ProductView,
    Order,
    OrderStatus,
    OrderItem,
    DeliveryMethod,
    OrderChannel,
    Transaction,
    TransactionType,
    TransactionStatus,
    TransactionPaymentMethod,
    Escrow,
    EscrowStatus,
    Dispute,
    DisputeStatus,
    DisputeReason,
    Wishlist,
    Review,
    Notification,
    NotificationType,
    PlatformRevenue,
    RevenueType
)

from .chat import (
    Conversation,
    ConversationType,
    ChatMessage,
    MessageType,
    ChatNotification
)

from .platform import (
    PlatformAdmin,
    PlatformAdminRole,
    PlatformAdminActivity,
    SystemSetting,
    PlatformFee,
    Report,
    Banner,
    PromoCode,
    PromoCodeUsage
)

# ── HeadlessPOS new models ──────────────────────────────────────────────────
from .tenants import (
    Tenant,
    TenantPlan,
)

from .staff import (
    StaffUser,
    StaffRole,
)

from .customers import (
    Customer,
)

from .pos import (
    POSTransaction,
    POSPaymentMethod,
)

from .campus import (
    University,
    Hall,
    DeliveryAddress,
    DeliveryRate,
)

from .marketplace import (
    MarketplaceCustomer,
)
# ───────────────────────────────────────────────────────────────────────────

__all__ = [
    # Users
    "User",
    "UserRole",
    "UserActivity",
    "UserSession",
    
    # Store
    "Store",
    "StoreStatus",
    "Account",
    "AccountType",
    "Subscription",
    "SubscriptionPlan",
    
    # Operations
    "Product",
    "ProductStatus",
    "Category",
    "ProductView",
    "Order",
    "OrderStatus",
    "OrderItem",
    "DeliveryMethod",
    "OrderChannel",
    "Transaction",
    "TransactionType",
    "TransactionStatus",
    "TransactionPaymentMethod",
    "Escrow",
    "EscrowStatus",
    "Dispute",
    "DisputeStatus",
    "DisputeReason",
    "Wishlist",
    "Review",
    "Notification",
    
    # Chat
    "Conversation",
    "ConversationType",
    "ChatMessage",
    "MessageType",
    "ChatNotification",
    
    # Platform
    "PlatformAdmin",
    "PlatformAdminRole",
    "PlatformAdminActivity",
    "SystemSetting",
    "PlatformFee",
    "Report",
    "Banner",
    "PromoCode",
    "PromoCodeUsage",

    # HeadlessPOS — new models
    "Tenant",
    "TenantPlan",
    "StaffUser",
    "StaffRole",
    "Customer",
    "POSTransaction",
    "POSPaymentMethod",

    # MedDeliv — new models
    "University",
    "Hall",
    "DeliveryAddress",
    "DeliveryRate",
    "MarketplaceCustomer",
]
